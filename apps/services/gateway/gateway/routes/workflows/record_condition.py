"""The condition of a record trigger: one field gets one value (WS-STU BRAIN-5f).

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, slice 5f, task 6821. The filter of
a Studio trigger may hold ``"when": {"field": "status", "value": "Approved"}``. Then the
workflow starts only when that field BECOMES that value. ``core.studio_write_on`` is the one
reader of the flag. With an org off the flag, a stored ``when`` starts nothing, because
``triggers.event_trigger_matches`` refuses the key.

**Four callers.** ``crud.py`` asks :func:`problem` and :func:`save_problem` at a save.
``triggers.dispatch_event`` asks :func:`starts` for each workflow that hears the event.
``record_write.refusal_at_write`` asks :func:`refusal_at_write` before the claim.
``studio/data_publish.py`` asks :func:`gone` after a migration of the app (STU-MCP S3g).

**"Becomes".** The history row of the write (``change_id``) names the field, its new value
matches, its old value does not, and the record holds the value now. For a created record,
the row of the create must hold the value too. No later row may change the field. So a late
event of an earlier change starts nothing, and the event of the later change starts one run.
A fact that is missing starts nothing.

**At the write** the same history row must show that the condition of one trigger started
this run, so the condition of another trigger never answers for it.

**Whose rights.** The workflow owner reads, through ``record_values.open_source``, the
reader of 5d. A key that is unknown, sensitive, secret-named, computed or hidden is refused
before the record is read, for the owner of the app too.

**The compare** is ``studio_rules.guard_holds``. This module holds no other one. No log and
no row of a run holds a value: a log names a workflow, a code or a type of an error.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from acb_common.db import statement_ms
from acb_common.studio_fields import FieldSpec, is_blank
from acb_common.studio_rules import (
    Atom,
    ConstraintError,
    check_guard_fits,
    guard_holds,
    parse_guard,
)
from gateway.routes.workflows import park, record_values
from gateway.routes.workflows.core import _log, _tenant_session, parse_jsonb, studio_write_on
from sqlalchemy import text

#: The key inside the ``filter`` of a trigger.
WHEN = "when"
#: The types that a condition takes. Money and a relation wait for a decision.
TYPES = frozenset({"text", "select", "number", "date", "checkbox"})
#: The one deadline of all reads of one event, in seconds. The save of the
#: record waits for the event door, so the reads of every workflow share it.
BUDGET_S = 1.0

#: The op of the history row for each event that can meet a condition.
_OP_OF = {"studio.record.created": "create", "studio.record.updated": "update"}

#: The answers of :func:`starts`. FAULT is a read that broke or took too long, so nobody
#: knows if the change met the condition (BRAIN-5f-3a).
YES, NO, UNREAD, FAULT = "yes", "no", "unread", "fault"

#: The row of a run that did not start because the condition could not be read.
UNREAD_REASON = (
    "Skipped: the condition of the trigger could not be checked. The app or the field is "
    "closed to the owner of the workflow, or the check took too long."
)

#: The row of a change that possibly met the condition (:data:`FAULT`).
FAULT_REASON = (
    "Skipped: the condition of the trigger could not be read, because of a fault or because the "
    "check took too long."
)

GONE = "condition_gone"
#: For ``record_write.WORDS``.
WORDS: dict[str, str] = {
    GONE: "The record that started this workflow does not have the value of the trigger now.",
}

_TIMEOUT_SQL = "SELECT set_config('statement_timeout', :ms, true)"
_clock = time.monotonic


# ── The shape ───────────────────────────────────────────────────────────────


def offer() -> dict[str, list[str]]:
    """What the trigger form needs to list only the fields that :func:`save_problem` takes
    (BRAIN-5f-2): the types and the events. It is the offer and no check. The kinds of rule
    that compute a field and the secret names are in the same answer (``catalog.py``).
    Fence: ``recordCondition.json``, which the tests of the gateway and the editor read."""
    return {"types": sorted(TYPES), "events": sorted(_OP_OF)}


def of(config: Any) -> Any:
    """The ``when`` of a trigger config, or None."""
    flt = config.get("filter") if isinstance(config, Mapping) else None
    return flt.get(WHEN) if isinstance(flt, Mapping) else None


def has(config: Any) -> bool:
    """True when the filter holds the key, also with a bad value."""
    flt = config.get("filter") if isinstance(config, Mapping) else None
    return isinstance(flt, Mapping) and WHEN in flt


def problem(config: Any) -> str | None:
    """Why the trigger *config* may not hold its ``when``, in plain words, or
    None. Pure. The words hold no value."""
    from gateway.studio.preview import RECORD_EVENT_SOURCE

    when, flt = of(config), config.get("filter") or {}
    if str(config.get("source") or "").strip() != RECORD_EVENT_SOURCE:
        return "Only a record change of an app takes a condition"
    if not all(isinstance(flt.get(k), str) and flt[k].strip() for k in ("package_id", "object")):
        return "A condition needs the package_id and the object of the trigger"
    op = _OP_OF.get(str(config.get("event_type") or "").strip())
    if op is None or flt.get("op", op) != op or "timer" in flt:
        return "Only a created record or an updated record takes a condition"
    if not isinstance(when, dict) or set(when) != {"field", "value"}:
        return "A condition holds one field and one value"
    if is_blank(when["value"]):
        return "A condition needs a value"
    try:
        _guard(when)
    except ConstraintError:
        return "A condition holds the key of one field and one text, number or true or false"
    return None


def _guard(when: Mapping[str, Any]) -> tuple[Atom, ...]:
    guard: tuple[Atom, ...] = parse_guard(
        WHEN, [{"field": when["field"], "op": "eq", "value": when["value"]}])
    return guard


def _unfit(when: Mapping[str, Any], fields: Iterable[FieldSpec]) -> str | None:
    """Why the condition does not fit the *fields* of the list, or None. Pure."""
    fields = tuple(fields)
    kind = next((f.type for f in fields if f.key == when["field"]), "")
    if kind not in TYPES:
        return f"A condition cannot test the field '{when['field']}', because of its type"
    try:
        check_guard_fits(WHEN, _guard(when), fields)
    except ConstraintError:
        return f"The value of the condition is not a value of the field '{when['field']}'"
    return None


def gone(when: Any, obj: Any) -> bool:
    """True when no value of a record of *obj* can meet *when* (STU-MCP S3g). *obj* is the stored
    list of the app. The field is not there, a rule fills it, a condition may not show it, or the
    value does not fit it. The rights of the workflow owner are not a part of it. Pure."""
    from gateway.routes.workflows.record_write import _must_hide

    if not isinstance(when, Mapping) or set(when) != {"field", "value"}:
        return True
    field = next((f for f in obj.fields if f.key == when["field"]), None)
    return (field is None or _must_hide(field, field.key) or field.key in obj.computed
            or _unfit(when, obj.fields) is not None)


async def save_problem(db: Any, *, member: str, org: str, config: dict[str, Any]) -> str | None:
    """Why *member* may not store the trigger *config* with its ``when``, or
    None. *member* is the owner of the workflow, who reads the app at each event
    too. The caller asked :func:`problem` first."""
    from acb_common.studio_access import AccessChanged
    from gateway.studio.objects_store import ObjectStoreError
    from gateway.studio.packages_store import PackageStoreError

    flt, when = config["filter"], config["filter"][WHEN]
    try:
        source = await record_values.open_source(
            db, member=member, org=org, package_id=flt["package_id"], listing=flt["object"])
        if await source.refused(db, [when["field"]]):
            return (f"A condition may not test the field '{when['field']}'. The app does not have "
                    "it, computes it, or keeps it from the owner of the workflow")
    except (park.ParkRefused, AccessChanged, ObjectStoreError, PackageStoreError):
        return ("The owner of the workflow cannot read this list of the app now. The app must "
                "be published and not paused")
    return _unfit(when, source.obj.fields)


# ── Who hears the event ─────────────────────────────────────────────────────


def hears(config: Any, source: str, event_type: str, payload: dict[str, Any]) -> bool:
    """True when the trigger *config* holds a ``when``, and its other keys match
    the event. Pure. The condition itself is not checked here."""
    from gateway.routes.workflows.triggers import event_trigger_matches

    if not has(config):
        return False
    rest = {k: v for k, v in config["filter"].items() if k != WHEN}
    return bool(rest) and event_trigger_matches(
        {**config, "filter": rest}, source, event_type, payload)


def asked(
    org: str, rows: Iterable[Any], started: Iterable[Any], source: str, event_type: str,
    payload: dict[str, Any],
) -> dict[str, tuple[Any, list[dict[str, Any]]]]:
    """The workflows of *rows* that hear the event only with a condition: the
    first row of each, and the config of EACH such trigger. One true condition
    starts one run. A workflow of *started* has a trigger with no condition that
    matches, so its conditions do not matter. An org off the flag has none."""
    from gateway.studio.preview import RECORD_EVENT_SOURCE

    if source != RECORD_EVENT_SOURCE or not studio_write_on(org):
        return {}
    plain = {str(r.workflow_id) for r in started}
    out: dict[str, tuple[Any, list[dict[str, Any]]]] = {}
    for row in rows:
        config, wid = parse_jsonb(row.config, {}) or {}, str(row.workflow_id)
        if wid not in plain and hears(config, source, event_type, payload):
            out.setdefault(wid, (row, []))[1].append(config)
    return out


# ── The facts of the record ─────────────────────────────────────────────────


@dataclass(frozen=True)
class _Facts:
    """What the owner reads of one record for the fields of the conditions."""

    #: The fields that the owner may test. A refused key is not here.
    fields: tuple[FieldSpec, ...]
    now: Mapping[str, Any]
    #: The history row of the write that made the event, or None.
    change: Any = None
    #: The later rows, or None when there are too many to read.
    later: tuple[Any, ...] | None = ()


async def _read(
    db: Any, *, member: str, org: str, package_id: str, listing: str, record_id: str,
    keys: Iterable[str], change_id: int | None = None,
) -> _Facts:
    """The facts of the record *record_id* for the field *keys*. With
    *change_id*, the history row of that id and the later ones too."""
    source = await record_values.open_source(
        db, member=member, org=org, package_id=package_id, listing=listing, record_id=record_id)
    wanted = sorted(set(keys))
    bad = await source.refused(db, wanted)
    good = [k for k in wanted if k not in bad]
    if not good:
        return _Facts((), {})
    record = await source.record(db, record_id, good)
    change, later = ((None, ()) if change_id is None
                     else await source.changes(db, record_id, good, change_id))
    return _Facts(
        tuple(f for f in source.obj.fields if f.key in good), record.data, change, later)


def _keys(configs: Iterable[dict[str, Any]]) -> set[str]:
    return {str(of(c)["field"]) for c in configs if problem(c) is None}


def _testable(config: dict[str, Any], facts: _Facts) -> bool:
    return problem(config) is None and _unfit(of(config), facts.fields) is None


def _holds_now(config: dict[str, Any], facts: _Facts) -> bool:
    return _testable(config, facts) and guard_holds(_guard(of(config)), facts.now)


def _turned(config: dict[str, Any], facts: _Facts) -> bool:
    """True when the write of ``facts.change`` gave the field its value. Pure."""
    if facts.change is None or not _testable(config, facts):
        return False
    guard, key = _guard(of(config)), str(of(config)["field"])
    made = facts.change.op == "create"
    entry = facts.change.changes.get(key, {} if made else None)
    if facts.change.op != _OP_OF[str(config["event_type"]).strip()] or not isinstance(entry, dict):
        return False
    if not guard_holds(guard, {key: entry.get("new")}):
        return False
    # A viewer with a row rule reads no old value of the change that brought the
    # record into the rows of that viewer. So nobody can say "became".
    return made or ("old" in entry and not guard_holds(guard, {key: entry["old"]}))


def _became(config: dict[str, Any], facts: _Facts) -> bool:
    """True when the write of ``facts.change`` starts a run: it gave the field its
    value, and no later write changed that field. A later write has an event of its
    own, so a late event never starts a second run. Pure."""
    key = _turned(config, facts) and _holds_now(config, facts) and str(of(config)["field"])
    return bool(key) and facts.later is not None and not any(
        key in row.changes for row in facts.later)


def _by_run(config: dict[str, Any], facts: _Facts, run_id: str) -> bool:
    """True when the run *run_id* itself made the last change of the field, in an
    earlier write that its owner approved. Pure."""
    from gateway.routes.studio.invoke import WORKFLOW_RUN_VIA

    key = str(of(config)["field"])
    rows = [row for row in facts.later or () if key in row.changes]
    return bool(rows) and (rows[-1].via_kind, rows[-1].via_id) == (WORKFLOW_RUN_VIA, run_id)


# ── The event door ──────────────────────────────────────────────────────────


def names_field(configs: Iterable[dict[str, Any]], changed: Any) -> bool:
    """True when the write can have set the field of a condition of *configs*. *changed*
    holds the field keys of the event. The store fills more fields of a new record, such as
    a first state, and the event does not name them. So a create always counts. Pure."""
    good = [c for c in configs if problem(c) is None]
    if any(_OP_OF[str(c["event_type"]).strip()] == "create" for c in good):
        return True
    return isinstance(changed, list) and bool(_keys(good) & {str(k) for k in changed})


async def starts(
    org: str, link: tuple[str, str, int | None] | None, listing: str,
    asking: Iterable[tuple[str, str, list[dict[str, Any]]]],
) -> dict[str, str]:
    """:data:`YES`, :data:`NO`, :data:`UNREAD` or :data:`FAULT` for each ``(workflow id,
    owner, configs)`` of *asking*. It never raises.

    *link* is the package, the record and the history row of the write, from the
    emit of the door and never from a payload. With no link or no history row,
    nothing starts, and nothing is read.

    The reads run in sessions of their own, never in a session of the door, so a
    lost connection stops one workflow only. The workflows of one owner share one
    read, and all reads of the event share the deadline :data:`BUDGET_S`."""
    asking = list(asking)
    package_id, record_id, change_id = link or ("", "", None)
    if change_id is None:
        return {wid: NO for wid, _, _ in asking}
    # Another app than the one of the write never answers for it.
    heard = {wid: [c for c in configs if c["filter"].get("package_id") == package_id]
             for wid, _, configs in asking}
    keys: dict[str, set[str]] = {}
    for wid, owner, _ in asking:
        keys.setdefault(owner, set()).update(_keys(heard[wid]))
    out: dict[str, str] = {}
    known: dict[str, _Facts | str] = {}
    end = _clock() + BUDGET_S
    for wid, owner, _ in asking:
        if owner not in known:
            try:
                async with asyncio.timeout(max(0.0, end - _clock())):
                    known[owner] = await _of_owner(
                        org, owner, package_id, listing, record_id, change_id, keys[owner],
                        end)
            except Exception as exc:
                # Not cached: the next workflow of this owner reads again, in a new session.
                _log.warning("workflows.event_condition_unread", workflow_id=wid,
                             error=type(exc).__name__)
                out[wid] = FAULT
                continue
        facts = known[owner]
        if isinstance(facts, str):
            out[wid] = facts
        elif any(_became(c, facts) for c in heard[wid]):
            out[wid] = YES
        else:
            out[wid] = NO if any(_testable(c, facts) for c in heard[wid]) else UNREAD
    return out


async def _of_owner(
    org: str, owner: str, package_id: str, listing: str, record_id: str, change_id: int,
    keys: set[str], end: float,
) -> _Facts | str:
    """The facts for one owner, or the one answer for each workflow of that
    owner. A record that is gone, or that the owner may not open, is a plain no."""
    from acb_common.studio_access import AccessChanged

    async with _tenant_session(org) as db:
        # The database stops too, when the deadline ends the wait here.
        await db.execute(text(_TIMEOUT_SQL), {"ms": statement_ms(end - _clock())})
        try:
            return await _read(db, member=owner, org=org, package_id=package_id, listing=listing,
                               record_id=record_id, keys=keys, change_id=change_id)
        except AccessChanged:
            return UNREAD
        except park.ParkRefused as exc:
            return NO if exc.reason == record_values.SOURCE_GONE else UNREAD


# ── The write ───────────────────────────────────────────────────────────────


async def refusal_at_write(
    db: Any, *, org: str, owner: str, run: Any, run_id: str,
) -> str | None:
    """:data:`GONE` when the condition that started the run is not true now, or
    None. It runs in the transaction of the write, before the claim.

    One trigger answers for the run: the change of the run gave its field the value,
    and the field holds that value now. So the condition of another trigger never
    lets an old card write. A field that this run changed last passes, because an
    earlier write of the run may move its own record on.

    *run* is the stored run row with its ``trigger_payload`` and ``heard``, the
    configs of the enabled event triggers of the workflow now. When none of them
    hears the event, or when one with no condition does, there is nothing to
    check. So a run with no condition costs no statement more."""
    from gateway.routes.workflows.triggers import event_trigger_matches
    from gateway.studio.preview import RECORD_EVENT_SOURCE

    payload = parse_jsonb(run.trigger_payload, {}) or {}
    event = (RECORD_EVENT_SOURCE, str(run.event_type), payload)
    configs = [c for c in parse_jsonb(run.heard, []) or [] if isinstance(c, dict)]
    asking = [c for c in configs if hears(c, *event)]
    if not asking or any(event_trigger_matches(c, *event) for c in configs):
        return None
    try:
        async with db.begin_nested():
            facts = await _read(
                db, member=owner, org=org, package_id=str(run.package_id),
                listing=str(payload.get("object") or ""), record_id=str(run.record_id),
                keys=_keys(asking), change_id=run.change_id)
    except park.ParkRefused:
        return GONE
    except Exception as exc:
        # The text of a database error can hold a value, so only the type goes on.
        _log.warning("workflows.write_condition_unread", error=type(exc).__name__)
        from gateway.routes.workflows.record_write import WRITE_FAILED

        return WRITE_FAILED
    return None if any(
        _turned(c, facts) and (_holds_now(c, facts) or _by_run(c, facts, str(run_id)))
        for c in asking) else GONE
