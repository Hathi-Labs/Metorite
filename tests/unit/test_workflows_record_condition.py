"""WS-STU BRAIN-5f-1 (task 6821) — the condition of a record trigger, with no database.

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, section 5f. The real event door, the
real owner reader and the real store are in ``test_workflows_record_condition_r8.py``.
"""
from __future__ import annotations

import ast
import asyncio
import contextlib
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.studio_fields import parse_field_spec
from fastapi import HTTPException
from gateway.routes.workflows import crud, park, record_condition, record_values, triggers
from gateway.routes.workflows.crud import TriggerSpec, _validate_trigger_specs

ORG = "0d4b8f5e-0000-4000-8000-0000000000b2"
PKG = "7a1c0e55-0000-4000-8000-0000000000c3"
REC = "5e1f0c2a-0000-4000-8000-0000000000d4"
CREATED, UPDATED = "studio.record.created", "studio.record.updated"
_WF = Path(record_condition.__file__)


def _cfg(value: Any = "Approved", field: Any = "status", *, event: str = UPDATED,
         **flt: Any) -> dict[str, Any]:
    return {"source": "studio", "event_type": event, "filter": {
        "package_id": PKG, "object": "claim", "when": {"field": field, "value": value}, **flt}}


def _payload(op: str = "update") -> dict[str, Any]:
    return {"package_id": PKG, "object": "claim", "op": op, "record_id": REC}


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", ORG, raising=False)


# ── The shape ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("config", [
    _cfg(), _cfg(5, "qty"), _cfg(True, "done"), _cfg(False, "done"), _cfg(event=CREATED),
    _cfg(op="update"), _cfg(event=CREATED, op="create")])
def test_the_one_shape_passes(config: dict) -> None:
    assert record_condition.problem(config) is None
    _validate_trigger_specs([TriggerSpec(kind="event", config=config)])


def _with(when: Any) -> dict[str, Any]:
    config = _cfg()
    config["filter"]["when"] = when
    return config


_BAD: dict[str, dict[str, Any]] = {
    "null": _with(None), "text": _with("Approved"), "empty": _with({}),
    "no_value": _with({"field": "status"}), "no_field": _with({"value": "x"}),
    "a_mode": _with({"field": "status", "value": "x", "mode": "becomes"}),
    "an_op": _with({"field": "status", "value": "x", "op": "ne"}),
    "two": _with([{"field": "status", "value": "x"}]),
    "all": _with({"all": [{"field": "status", "value": "x"}]}),
    "blank": _cfg(""), "spaces": _cfg("  "), "none": _cfg(None),
    "a_list": _cfg(["x"]), "money": _cfg({"minor": 1, "currency": "INR"}),
    "bad_key": _cfg(field="Status Of"), "key_no_text": _cfg(field=5), "long": _cfg("x" * 5000),
    "deleted": _cfg(event="studio.record.deleted"), "any_event": _cfg(event=""),
    "other_op": _cfg(op="create"), "breach": _cfg(op="breach", timer="due"),
    "no_app": {**_cfg(), "filter": {"object": "claim", "when": {"field": "a", "value": "b"}}},
    "no_list": {**_cfg(), "filter": {"package_id": PKG, "when": {"field": "a", "value": "b"}}},
    "a_form": {**_cfg(), "source": "studio.form"}, "crm": {**_cfg(), "source": "crm"},
}


@pytest.mark.parametrize("name", sorted(_BAD))
def test_each_other_shape_is_a_422_and_names_no_value(name: str) -> None:
    with pytest.raises(HTTPException) as exc:
        _validate_trigger_specs([TriggerSpec(kind="event", config=_BAD[name])])
    assert exc.value.status_code == 422
    assert "xxxx" not in str(exc.value.detail) and "INR" not in str(exc.value.detail)


# ── The fields and the types ────────────────────────────────────────────────

_FIELDS = tuple(parse_field_spec(f) for f in [
    {"key": "status", "type": "select", "options": ["Pending", "Approved"]},
    {"key": "note", "type": "text"}, {"key": "qty", "type": "number"},
    {"key": "day", "type": "date"}, {"key": "done", "type": "checkbox"},
    {"key": "days", "type": "date", "many": True}, {"key": "cost", "type": "money"},
    {"key": "who", "type": "person"}, {"key": "at", "type": "datetime"},
    {"key": "tags", "type": "multiSelect", "options": ["a"]}])


@pytest.mark.parametrize(("field", "value"), [
    ("status", "Approved"), ("note", "Bolts"), ("qty", 5), ("day", "2026-12-25"),
    ("done", True), ("done", False)])
def test_a_value_of_the_field_fits(field: str, value: Any) -> None:
    assert record_condition._unfit({"field": field, "value": value}, _FIELDS) is None


@pytest.mark.parametrize(("field", "value"), [
    ("status", "Aproved"), ("status", True), ("qty", "5"), ("qty", True), ("day", "25-12-2026"),
    ("done", "yes"), ("done", 1), ("days", "2026-12-25"), ("cost", 5), ("who", "a@b.test"),
    ("at", "2026-12-25T10:00:00Z"), ("tags", "a"), ("gone", "x")])
def test_a_value_that_does_not_fit_is_refused_and_not_named(field: str, value: Any) -> None:
    said = record_condition._unfit({"field": field, "value": value}, _FIELDS)
    assert said and field in said
    assert not isinstance(value, str) or len(value) < 4 or value not in said


# ── Becomes ─────────────────────────────────────────────────────────────────

_GOOD = {"old": "Pending", "new": "Approved"}


def _facts(now: Any, change: Any, *, op: str = "update") -> record_condition._Facts:
    return record_condition._Facts(
        _FIELDS, {} if now is None else {"status": now},
        None if change is None else SimpleNamespace(
            op=op, changes={} if change == {} else {"status": change}))


@pytest.mark.parametrize(("now", "change", "yes"), [
    ("Approved", {"old": "Pending", "new": "Approved"}, True),
    ("Approved", {"old": None, "new": "Approved"}, True),
    # The first of two fast changes, that comes late: this write gave another value.
    ("Approved", {"old": None, "new": "Pending"}, False),
    # The old value matches too, so nothing became.
    ("Approved", {"old": "Approved", "new": "Approved"}, False),
    # The record moved on.
    ("Pending", {"old": "Pending", "new": "Approved"}, False),
    (None, {"old": "Pending", "new": "Approved"}, False),
    # The missing facts.
    ("Approved", {"new": "Approved"}, False),
    ("Approved", {"old": "Pending"}, False),
    ("Approved", {}, False),
    ("Approved", None, False),
    ("Approved", "Approved", False),
])
def test_an_update_becomes_the_value(now: Any, change: Any, yes: bool) -> None:
    assert record_condition._became(_cfg(), _facts(now, change)) is yes


@pytest.mark.parametrize(("now", "change", "yes"), [
    ("Approved", {"old": None, "new": "Approved"}, True),
    ("Approved", {"old": None, "new": "Pending"}, False),
    ("Pending", {"old": None, "new": "Approved"}, False),
    ("Approved", {}, False),
])
def test_a_created_record_has_the_value_from_its_create(now: Any, change: Any, yes: bool) -> None:
    assert record_condition._became(_cfg(event=CREATED), _facts(now, change, op="create")) is yes


def _later(key: str, *, via: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(changes={key: {}}, via_kind="workflow_run" if via else None, via_id=via)


@pytest.mark.parametrize(("later", "yes"), [
    ((), True), ((_later("note"),), True), ((_later("status"),), False),
    ((_later("note"), _later("status"), _later("note")), False),
    # More rows than one page: nobody knows what came later.
    (None, False)])
def test_a_later_change_of_the_field_has_its_own_event(later: Any, yes: bool) -> None:
    facts = replace(_facts("Approved", _GOOD), later=later)
    assert record_condition._became(_cfg(), facts) is yes


def test_the_event_and_the_history_row_name_one_act() -> None:
    change = {"old": None, "new": "Approved"}
    assert not record_condition._became(_cfg(), _facts("Approved", change, op="create"))
    assert not record_condition._became(_cfg(event=CREATED), _facts("Approved", change))
    assert not record_condition._became(_cfg(), _facts("Approved", change, op="delete"))


def test_a_checkbox_with_no_value_reads_as_not_ticked() -> None:
    """The one rule of ``guard_holds``: a change from no value to false is no change."""
    def became(old: Any, new: Any, want: bool) -> bool:
        facts = record_condition._Facts(_FIELDS, {"done": new}, SimpleNamespace(
            op="update", changes={"done": {"old": old, "new": new}}))
        return record_condition._became(_cfg(want, "done"), facts)

    assert became(None, True, True) and became(True, False, False)
    assert not became(None, False, False)


# ── Who hears the event ─────────────────────────────────────────────────────


def _row(config: dict, wid: str = "w1", owner: str = "a@b.test") -> SimpleNamespace:
    return SimpleNamespace(config=config, workflow_id=wid, owner_email=owner)


def _asked(rows: list[Any], source: str = "studio", event: str = UPDATED,
           payload: dict | None = None) -> dict[str, list[dict]]:
    payload = payload or _payload()
    plain = triggers._candidates(rows, source, event, payload)
    got = record_condition.asked(ORG, rows, plain, source, event, payload)
    return {wid: configs for wid, (_row_, configs) in got.items()}


def test_a_condition_never_makes_a_plain_candidate(on: None) -> None:
    """The matcher refuses the key. So an org off the flag, and old code, start nothing."""
    assert not triggers.event_trigger_matches(_cfg(), "studio", UPDATED, _payload())
    assert _asked([_row(_cfg())]) == {"w1": [_cfg()]}


def test_with_the_flag_off_nobody_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "", raising=False)
    assert _asked([_row(_cfg())]) == {}


def test_each_other_key_of_the_filter_still_decides(on: None) -> None:
    rows = [_row(_cfg())]
    assert _asked(rows, event=CREATED) == {} and _asked(rows, source="zoho") == {}
    assert _asked(rows, payload={**_payload(), "object": "other"}) == {}
    assert _asked(rows, payload={**_payload(), "package_id": ORG}) == {}


def test_every_condition_of_a_workflow_counts_and_a_plain_trigger_ends_the_question(
        on: None) -> None:
    second = _cfg("Paid")
    assert _asked([_row(_cfg()), _row(second)]) == {"w1": [_cfg(), second]}
    plain = _cfg()
    del plain["filter"]["when"]
    assert _asked([_row(_cfg()), _row(plain), _row(second, "w2")]) == {"w2": [second]}


# ── The reads of one event ──────────────────────────────────────────────────

LINK = (PKG, REC, 7)


@pytest.fixture
def sessions(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    opened: list[str] = []

    @contextlib.asynccontextmanager
    async def session(org: str) -> Any:
        opened.append(org)

        async def execute(*_a: Any) -> None:
            return None

        yield SimpleNamespace(execute=execute)

    monkeypatch.setattr(record_condition, "_tenant_session", session)
    return opened


def _starts(asking: list[tuple[str, str, list[dict]]], link: Any = LINK) -> dict[str, str]:
    return asyncio.run(record_condition.starts(ORG, link, "claim", asking))


def test_the_workflows_of_one_owner_share_one_read(monkeypatch, sessions) -> None:
    reads: list[tuple[str, set[str]]] = []

    async def read(_db: Any, *, member: str, keys: Any, **_k: Any) -> Any:
        reads.append((member, set(keys)))
        return _facts("Approved", _GOOD)

    monkeypatch.setattr(record_condition, "_read", read)
    got = _starts([("w1", "a", [_cfg()]), ("w2", "a", [_cfg("Pending")]),
                   ("w3", "a", [_cfg(5, "qty")]), ("w4", "b", [_cfg()])])
    assert got == {"w1": "yes", "w2": "no", "w3": "no", "w4": "yes"}
    assert reads == [("a", {"status", "qty"}), ("b", {"status"})] and sessions == [ORG, ORG]


@pytest.mark.parametrize("link", [None, (PKG, REC, None)])
def test_with_no_link_or_no_history_row_nothing_is_read(sessions, link) -> None:
    assert _starts([("w1", "a", [_cfg()])], link) == {"w1": "no"} and sessions == []


def test_a_fault_of_one_read_stops_one_workflow_only(monkeypatch, sessions, capfd) -> None:
    """Also for the next workflow of the same owner: it reads again, in a new session."""
    calls: list[str] = []

    async def read(_db: Any, *, member: str, **_k: Any) -> Any:
        calls.append(member)
        if len(calls) == 1:
            raise ConnectionError("lost while it read Zebra42")
        return _facts("Approved", _GOOD)

    monkeypatch.setattr(record_condition, "_read", read)
    got = _starts([(w, o, [_cfg()]) for w, o in (("w1", "a"), ("w2", "a"), ("w3", "b"))])
    assert got == {"w1": "unread", "w2": "yes", "w3": "yes"}
    assert calls == ["a", "a", "b"] and len(sessions) == 3
    assert "Zebra42" not in "".join(capfd.readouterr())


def test_one_deadline_covers_every_read(monkeypatch, sessions) -> None:
    monkeypatch.setattr(record_condition, "BUDGET_S", 0.2)

    async def read(*_a: Any, **_k: Any) -> Any:
        await asyncio.sleep(30)

    monkeypatch.setattr(record_condition, "_read", read)
    clock = record_condition._clock()
    got = _starts([(f"w{i}", f"o{i}", [_cfg()]) for i in range(40)])
    assert set(got.values()) == {"unread"} and len(got) == 40
    # A deadline for each read takes 40 times 0.2 s, so 8 s. The one deadline takes 0.2 s.
    assert record_condition._clock() - clock < 4


@pytest.mark.parametrize(("reason", "answer"), [
    (record_values.SOURCE_GONE, "no"), (record_values.SOURCE_CLOSED, "unread"),
    (record_values.SOURCE_OTHER, "unread"), (record_values.SOURCE_FIELD, "unread")])
def test_a_refusal_of_the_owner_is_no_start(monkeypatch, sessions, reason, answer) -> None:
    async def read(*_a: Any, **_k: Any) -> Any:
        raise park.ParkRefused(reason, "status")

    monkeypatch.setattr(record_condition, "_read", read)
    assert _starts([("w1", "a", [_cfg()]), ("w2", "a", [_cfg()])]) == {"w1": answer, "w2": answer}
    assert len(sessions) == 1


def test_a_refused_field_is_said_and_the_other_workflow_goes_on(monkeypatch, sessions) -> None:
    async def read(*_a: Any, **_k: Any) -> Any:
        facts = _facts("Approved", _GOOD)
        return record_condition._Facts(tuple(f for f in facts.fields if f.key != "note"),
                                       facts.now, facts.change)

    monkeypatch.setattr(record_condition, "_read", read)
    got = _starts([("w1", "a", [_cfg("x", "note")]), ("w2", "a", [_cfg()])])
    assert got == {"w1": "unread", "w2": "yes"}


# ── The check before the write ──────────────────────────────────────────────


class _Db:
    @contextlib.asynccontextmanager
    async def begin_nested(self) -> Any:
        yield self


def _at_write(monkeypatch, heard: list[dict] | None, facts: Any) -> tuple[str | None, int]:
    reads: list[int] = []

    async def read(*_a: Any, **k: Any) -> Any:
        assert k["member"] == "a@b.test" and k["change_id"] == 7
        reads.append(1)
        if isinstance(facts, Exception):
            raise facts
        return facts

    monkeypatch.setattr(record_condition, "_read", read)
    run = SimpleNamespace(trigger_payload=_payload(), heard=heard, event_type=UPDATED,
                          package_id=PKG, record_id=REC, change_id=7)
    got = asyncio.run(record_condition.refusal_at_write(
        _Db(), org=ORG, owner="a@b.test", run=run, run_id="r1"))
    return got, len(reads)


def test_the_write_asks_for_the_condition_that_started_the_run(monkeypatch) -> None:
    def at(now: Any, *later: Any) -> Any:
        return replace(_facts(now, _GOOD), later=later)

    gone, pending = record_condition.GONE, _cfg("Pending")
    assert _at_write(monkeypatch, [_cfg()], at("Approved")) == (None, 1)
    assert _at_write(monkeypatch, [_cfg()], at("Pending")) == (gone, 1)
    assert _at_write(monkeypatch, [pending, _cfg()], at("Approved")) == (None, 1)
    # The value of ANOTHER trigger holds now. It did not start this run.
    assert _at_write(monkeypatch, [pending, _cfg()], at("Pending")) == (gone, 1)
    # The condition is new or changed since the start, or the change is not readable.
    assert _at_write(monkeypatch, [pending], at("Pending")) == (gone, 1)
    assert _at_write(monkeypatch, [_cfg()], _facts("Approved", None)) == (gone, 1)
    # It went away and came back: the value holds.
    twice = (_later("status"), _later("status"))
    assert _at_write(monkeypatch, [_cfg()], at("Approved", *twice)) == (None, 1)
    # The last change of the field is a write of this run, or not.
    mine, other = _later("status", via="r1"), _later("status", via="r2")
    assert _at_write(monkeypatch, [_cfg()], at("Pending", mine, _later("note"))) == (None, 1)
    for later in ([other], [mine, _later("status")], [_later("note", via="r1")]):
        assert _at_write(monkeypatch, [_cfg()], at("Pending", *later)) == (gone, 1)
    many = replace(at("Pending"), later=None)
    assert _at_write(monkeypatch, [_cfg()], many) == (gone, 1)
    assert _at_write(monkeypatch, [_cfg()], park.ParkRefused(record_values.SOURCE_GONE)) == (gone, 1)
    assert _at_write(monkeypatch, [_cfg()], RuntimeError("x")) == ("write_failed", 1)


def test_a_run_with_no_condition_reads_nothing_at_the_write(monkeypatch) -> None:
    plain = _cfg()
    del plain["filter"]["when"]
    for heard in (None, [], [plain], [_cfg(), plain], [_cfg(event=CREATED)]):
        assert _at_write(monkeypatch, heard, None) == (None, 0), heard


# ── The save and the copy ───────────────────────────────────────────────────

OWNER = "a@b.test"


def _save(monkeypatch, *, user: str = OWNER, old: list[dict] = (), wrong: str | None = None,
          config: dict | None = None) -> list[str]:
    asked: list[str] = []

    async def save_problem(_db: Any, *, member: str, org: str, config: dict) -> str | None:
        assert org == ORG
        asked.append(member)
        return wrong

    monkeypatch.setattr(record_condition, "save_problem", save_problem)
    row = SimpleNamespace(owner_email=OWNER, organization_id=ORG)
    asyncio.run(crud._check_conditions(
        None, row, SimpleNamespace(email=user),
        [SimpleNamespace(kind="event", config=c, enabled=True) for c in old],
        [TriggerSpec(kind="event", config=config or _cfg())]))
    return asked


def test_the_owner_with_the_flag_stores_a_condition_that_fits(monkeypatch, on) -> None:
    assert _save(monkeypatch) == [OWNER]
    with pytest.raises(HTTPException) as exc:
        _save(monkeypatch, wrong="No")
    assert (exc.value.status_code, exc.value.detail) == (422, "No.")


def test_another_member_stores_no_condition_and_learns_nothing(monkeypatch, on) -> None:
    with pytest.raises(HTTPException) as exc:
        _save(monkeypatch, user="other@b.test", wrong="A secret of the app")
    assert (exc.value.status_code, exc.value.detail) == (403, crud.FOREIGN_STUDIO_TRIGGER)
    assert _save(monkeypatch, user="other@b.test", old=[_cfg()]) == []


def test_with_the_flag_off_a_new_condition_is_the_422_of_an_unknown_key(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "", raising=False)
    for old in ([], [_cfg("Paid")]):
        with pytest.raises(HTTPException) as exc:
            _save(monkeypatch, old=old)
        assert (exc.value.status_code, exc.value.detail) == (
            422, "Unknown trigger filter key 'when'")
    assert _save(monkeypatch, old=[{**_cfg(), "timer_arm": "x"}]) == []


def _copy(monkeypatch, user: str, wrong: str | None = None) -> list[dict]:
    async def save_problem(_db: Any, *, member: str, **_k: Any) -> str | None:
        assert member == user
        return wrong

    monkeypatch.setattr(record_condition, "save_problem", save_problem)
    row = SimpleNamespace(owner_email=OWNER, organization_id=ORG)
    trigs = [{"kind": "event", "config": _cfg()}, {"kind": "schedule", "config": {"cron": "x"}}]
    got = asyncio.run(crud._conditions_for_copy(
        None, row, SimpleNamespace(email=user), trigs))
    return [t["kind"] for t in got]


def test_a_copy_for_another_owner_takes_a_condition_only_after_the_check(monkeypatch, on) -> None:
    assert _copy(monkeypatch, OWNER) == ["event", "schedule"]
    assert _copy(monkeypatch, "other@b.test") == ["event", "schedule"]
    assert _copy(monkeypatch, "other@b.test", "No") == ["schedule"]
    monkeypatch.setattr(get_settings(), "workflow_studio_write_orgs", "", raising=False)
    assert _copy(monkeypatch, "other@b.test") == ["schedule"]
    assert _copy(monkeypatch, OWNER) == ["event", "schedule"]


# ── The source fences ───────────────────────────────────────────────────────


def test_the_module_holds_no_compare_and_no_reader_of_its_own() -> None:
    """The compare is ``guard_holds`` and the reader is ``open_source``. No text of an
    error and no value reaches a log."""
    tree = ast.parse(_WF.read_text(encoding="utf-8"))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    called = {getattr(n.func, "attr", getattr(n.func, "id", "")) for n in ast.walk(tree)
              if isinstance(n, ast.Call)}
    assert "guard_holds" in names and "open_source" in called
    assert not {"running_app", "row_viewer", "get_record", "_atom_holds"} & (names | called)
    logged = {k.arg for n in ast.walk(tree) if isinstance(n, ast.Call)
              and isinstance(n.func, ast.Attribute) and getattr(n.func.value, "id", "") == "_log"
              for k in n.keywords}
    assert logged == {"workflow_id", "error"}


def test_the_values_of_5d_and_the_condition_read_through_one_function() -> None:
    root = _WF.parent
    hits = {p.name for p in root.glob("*.py")
            for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
            if isinstance(n, ast.Call) and getattr(
                n.func, "attr", getattr(n.func, "id", "")) == "running_app"}
    assert hits <= {"record_values.py", "record_offer.py"} and "record_values.py" in hits
