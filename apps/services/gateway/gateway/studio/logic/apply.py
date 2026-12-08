"""Run a logic module and apply what it proposes (STU-B4a, ``ai_studio.md`` §3.7).

Two functions. :func:`run_module` reads the input and runs the module with a
reader. :func:`apply_proposed_writes` checks the proposal and applies it with
ONE ``objects_store.apply_writes`` call, so the batch is all or none.

**What is refused, and when.** Each refusal below is a :class:`LogicRefused`
and comes BEFORE any write statement. Only :func:`apply_proposed_writes` reads
the object rows, and only after the shape checks.

* A proposal that is not a list or a :class:`~gateway.studio.logic.ModuleResult`,
  or an item that is not a :class:`~gateway.studio.logic.ProposedWrite` of the
  right shape: ``logic_bad_output``.
* A reply of a result (OPM-1e-1) with a key outside ``reply_keys`` of the
  module, or a value that is not a bool or a str of at most ``MAX_REPLY_TEXT``
  characters: ``logic_bad_output``. :func:`unwrap` checks it.
* A proposal past ``MAX_WRITES_PER_BATCH`` (the cap of the store): ``too_many_writes``.
* An ``(object, op)`` outside the ``writes`` of the module:
  ``logic_undeclared_write``. A read outside ``reads`` is ``logic_undeclared_read``.
* An object that THIS package does not hold: ``object_missing``. The lookup
  takes the package id of the door, so the object of another package or org
  is never found.
* A module that raises: ``logic_failed``. Nothing is applied. The log line
  names the exception type and never its text, because a text can hold data.
* A module that raises :class:`~gateway.studio.logic.ModuleRefused` (OPM-1c):
  its code, from the closed list ``MODULE_CODES``, with one fixed sentence.
* An input that the model refuses: ``bad_input``. OPM-1e-3: :func:`input_problems`
  names each input that does not fit, with one sentence. A sentence is fixed
  here for each pydantic error type, or it is the text of an
  :class:`~gateway.studio.logic.InputProblem`. The text of a plain error never
  leaves. With no named input, the fixed sentence stays.
* A read or a run past the deadline of a module under the org lock (OPM-1c):
  ``store_busy``. The door answers 503 with ``Retry-After``.

**The audit.** One ``app_audit`` row for each write, in the SAME transaction.
The outcome is ``ran``, or ``simulated`` for a preview. The row holds the
object name, the op and the record id, and no value. ``via`` is None: the
change history has no ``logic`` kind yet, and a migration is not in this slice.

**The preview.** The batch runs in a SAVEPOINT that ALWAYS rolls back. No row
stays, and the caller emits no event.

**The writer (OPM-1a).** Each ``apply_writes`` call here passes
``logic_module`` with the name of the module that ran. The store then lets the
batch write an object whose ``writer`` is that module. This file is the ONLY
caller that passes it (fence ``test_studio_append_only.py``).

The module opens no session and holds no ``db``: ``db`` stays here.
"""

from __future__ import annotations

import dataclasses
import re
import uuid
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from acb_common import get_logger, studio_query
from acb_common.studio_access import Viewer
from acb_common.studio_rules import MAX_WRITES_PER_BATCH
from pydantic import BaseModel, ValidationError

from gateway.studio import logic as _logic
from gateway.studio import objects_store
from gateway.studio.logic import (
    InputProblem,
    LogicModule,
    ModuleRefused,
    ModuleResult,
    ProposedWrite,
    Reader,
)

__all__ = [
    "AppliedWrite",
    "LogicRefused",
    "apply_proposed_writes",
    "input_problems",
    "run_module",
    "unwrap",
]

_log = get_logger("gateway.studio.logic")

OBJECT_MISSING = "object_missing"
BAD_INPUT = "bad_input"
LOGIC_FAILED = "logic_failed"
BAD_OUTPUT = "logic_bad_output"
UNDECLARED_WRITE = "logic_undeclared_write"
TOO_MANY_WRITES = "too_many_writes"
UNDECLARED_READ = "logic_undeclared_read"
#: A batch that the store refused. The door maps ``cause`` as it maps a direct write.
RECORD_REFUSED = "record_refused"
#: OPM-1c. A module under the org lock passed its deadline. The door answers 503.
STORE_BUSY = "store_busy"

_TEXTS = {
    BAD_INPUT: "The input does not fit this logic module, so send the input that it declares.",
    LOGIC_FAILED: "This logic module failed, so nothing was written.",
    BAD_OUTPUT: "This logic module gave a bad proposal, so nothing was written.",
    UNDECLARED_WRITE: "This logic module proposed a write that it does not declare, "
                      "so nothing was written.",
    UNDECLARED_READ: "This logic module read an object that it does not declare, "
                     "so nothing was written.",
    TOO_MANY_WRITES: f"A logic module may propose at most {MAX_WRITES_PER_BATCH} writes, "
                     "so nothing was written.",
    OBJECT_MISSING: "This package holds no object for this action yet, so publish the package.",
    STORE_BUSY: "The records of your organization are busy, so nothing was written. "
                "Try again in a moment.",
    # OPM-1c: the closed list of ModuleRefused. ``bad_input`` is above.
    _logic.POSTING_TOO_LARGE: f"This posting needs more than {MAX_WRITES_PER_BATCH} writes, "
                              "so nothing was written. Post fewer lines.",
    _logic.UNKNOWN_ITEM: "A line names an item that does not exist, so nothing was written.",
    _logic.UNKNOWN_LOCATION: "A line names a location that does not exist, "
                             "so nothing was written.",
    _logic.LOCATION_KIND: "A line names a location that is not an own location, "
                          "so nothing was written.",
    _logic.REVERSAL_BLOCKED: "This posting would leave an item with a stock value that "
                             "its stock does not carry, so nothing was written.",
}

_OPS = ("create", "update", "delete")


class LogicRefused(Exception):
    """A refusal that the door answers. ``code`` is one of the codes above,
    and ``message`` is one fixed sentence. ``cause`` holds the error of the
    store for a batch that the store refused, so the door maps it as it maps
    a direct write. The text holds no value.

    OPM-1e-3: ``fields`` holds the ``(field, sentence)`` pairs of a
    ``bad_input`` that names its inputs (:func:`input_problems`). Then
    ``message`` is the sentence of the first pair, after its line number."""

    def __init__(self, code: str, cause: Exception | None = None, *,
                 fields: tuple[tuple[str, str], ...] = ()) -> None:
        super().__init__(code)
        self.code = code
        self.fields = fields
        self.message = _where(*fields[0]) if fields else _TEXTS.get(code, _TEXTS[LOGIC_FAILED])
        self.cause = cause


# --- OPM-1e-3: the inputs that a bad_input names ------------------------------

#: The most inputs that one refusal names.
MAX_FIELD_ERRORS = 10
#: One key of a field path. The form of a body key of a manifest.
_SEGMENT = re.compile(r"[a-z][a-z0-9_]{0,47}")
#: The most rows of a lines group (``MAX_WRITES_PER_BATCH`` is far below it).
_MAX_INDEX = 1000
#: The sentence of an input that a pydantic error type names. Each is fixed
#: here and never echoes the input. Pydantic's own text can quote the input.
_TYPE_TEXTS = {
    "missing": "This input is empty. Fill it in.",
    "extra_forbidden": "This logic module does not take this input. Remove it.",
    "string_too_long": "This text is too long. Make it shorter.",
    "too_long": "This list has too many rows. Send fewer rows.",
    "decimal_max_places": "This number has too many decimal places. Round it.",
    "greater_than": "This number is too small. Enter a larger number.",
    "greater_than_equal": "This number is too small. Enter a larger number.",
    "less_than": "This number is too large. Enter a smaller number.",
    "less_than_equal": "This number is too large. Enter a smaller number.",
    "literal_error": "This value is not one of the values of the list. Choose one from the list.",
    "uuid_parsing": "This input names no record. Choose a record again.",
    "uuid_type": "This input names no record. Choose a record again.",
}
#: The sentence of an input that no entry above names.
_FIELD_TEXT = "This input does not fit. Check it and send again."


def _field_path(loc: tuple[Any, ...]) -> str | None:
    """The input that *loc* names, as ``key`` or ``key.<index>.key``, or None.
    A deeper path stops at the input of the line: ``lines.0.rate.currency``
    names ``lines.0.rate``. A key out of the name grammar names nothing."""
    def key(x: Any) -> bool:
        return type(x) is str and _SEGMENT.fullmatch(x) is not None

    if not loc or not key(loc[0]):
        return None
    if len(loc) >= 3 and type(loc[1]) is int and 0 <= loc[1] < _MAX_INDEX and key(loc[2]):
        return f"{loc[0]}.{loc[1]}.{loc[2]}"
    return loc[0]


def _problem_text(text: Any) -> str | None:
    """The sentence of an :class:`InputProblem`, or None when it does not fit:
    one line of printable text, at most ``MAX_PROBLEM_TEXT`` characters."""
    if type(text) is not str or not text.strip() or len(text) > _logic.MAX_PROBLEM_TEXT:
        return None
    return text if text.isprintable() else None


def _where(field: str, text: str) -> str:
    """The message of a refusal that names *field*: the sentence, after the
    number of its line for an input of a line (``Line 1: ...``)."""
    parts = field.split(".")
    if len(parts) == 3:
        return f"Line {int(parts[1]) + 1}: {text}"
    return text


def input_problems(exc: ValidationError) -> tuple[tuple[str, str], ...]:
    """The ``(field, sentence)`` pairs of a refused input (OPM-1e-3), at most
    :data:`MAX_FIELD_ERRORS`, one for each field. An
    :class:`~gateway.studio.logic.InputProblem` gives its own path, after the
    path of the model that raised it, and its own sentence. Each other error
    takes the fixed sentence of its type. An error that names no input, such as a
    plain ``ValueError`` of a model validator, gives no pair."""
    out: dict[str, str] = {}
    for err in exc.errors(include_url=False, include_input=False):
        loc = tuple(err.get("loc") or ())
        raised = (err.get("ctx") or {}).get("error")
        if isinstance(raised, InputProblem):
            path, text = _field_path(loc + raised.field), _problem_text(raised.text)
            if text is None:
                path = None
        else:
            path = _field_path(loc)
            text = _TYPE_TEXTS.get(str(err.get("type")), _FIELD_TEXT)
        if path is not None and text is not None and path not in out:
            out[path] = text
        if len(out) >= MAX_FIELD_ERRORS:
            break
    return tuple(out.items())


@dataclasses.dataclass(frozen=True)
class AppliedWrite:
    """One write that ran: for the answer, the audit row and the record event.
    It holds ids, names and the changed keys, and no value."""

    object_id: str
    object_name: str
    op: str
    record_id: str | None
    changed: tuple[str, ...]
    #: D22c-1 fix round 3. The history row of the write, or None: an update
    #: that changed no value, a preview, or a store that gave no id.
    change_id: int | None = None


class _Reader:
    """The reader of one run (see :class:`~gateway.studio.logic.Reader`).

    It holds two closures over the session and no attribute that names it.
    The module calls it and its ``get``, and nothing else."""

    __slots__ = ("_get", "_read")

    def __init__(self, read: Callable[..., Awaitable[list[dict[str, Any]]]],
                 get: Callable[[str, str], Awaitable[dict[str, Any] | None]]) -> None:
        self._read = read
        self._get = get

    async def __call__(self, object_name: str, *, filter: Any = None, sort: Any = None,
                       limit: Any = None, offset: Any = None) -> list[dict[str, Any]]:
        return await self._read(object_name, filter=filter, sort=sort, limit=limit,
                                offset=offset)

    async def get(self, object_name: str, record_id: str) -> dict[str, Any] | None:
        return await self._get(object_name, record_id)


def _guards(db: Any, *, package_id: str, module: LogicModule, store: Any,
            own: list[BaseException], budget: Callable[[], float] | None) -> tuple[
                Callable[[BaseException], BaseException], Callable[[], float | None],
                Callable[[str], Awaitable[Any]]]:
    """The three helpers of a reader: *mine* records an error of the reader,
    *left* gives the budget that is left (or raises ``store_busy``), and
    *object_of* finds a declared object of the package, once for each name."""
    objects: dict[str, Any] = {}

    def mine(exc: BaseException) -> BaseException:
        own.append(exc)
        return exc

    def left() -> float | None:
        if budget is None:
            return None
        rest = budget()
        if rest <= 0:
            raise mine(LogicRefused(STORE_BUSY))
        return rest

    async def object_of(object_name: str) -> Any:
        if object_name not in module.reads:
            raise mine(LogicRefused(UNDECLARED_READ))
        if object_name not in objects:
            obj = await store.get_object_by_name(db, object_name, package_id=package_id)
            if obj is None:
                raise mine(LogicRefused(OBJECT_MISSING))
            objects[object_name] = obj
        return objects[object_name]

    return mine, left, object_of


def _reader(db: Any, *, package_id: str, viewer: Viewer, module: LogicModule,
            store: Any, own: list[BaseException],
            budget: Callable[[], float] | None = None) -> Reader:
    """The reader of one run, in the session *db*, with *viewer* of the caller.
    ``reader(...)`` runs ``query_records`` and ``reader.get(...)`` runs
    ``get_record``. It reads only an object in the ``reads`` of *module*, and
    only of the package *package_id*.

    *budget* (OPM-1c) gives the seconds that are left before the deadline of a
    module under the org lock. Each read passes it to the store as
    ``budget_s``. A read with no time left, and a read that the store stops at
    the budget, raise ``store_busy``.

    *own* is the list of the errors that THIS reader raised. :func:`run_module`
    tells a platform error from a module error by object identity against it,
    so a module cannot forge one: it never holds the list."""
    mine, left, object_of = _guards(db, package_id=package_id, module=module, store=store,
                                    own=own, budget=budget)

    async def read(object_name: str, *, filter: Any = None, sort: Any = None,
                   limit: Any = None, offset: Any = None) -> list[dict[str, Any]]:
        try:
            rest = left()
            obj = await object_of(object_name)
            page = await store.query_records(
                db, package_id=package_id, object_id=obj.id, viewer=viewer,
                filter=filter, sort=sort, limit=limit, offset=offset,
                **({} if rest is None else {"budget_s": rest}))
        except LogicRefused:
            raise
        except studio_query.QueryError as exc:
            if budget is not None and exc.code == studio_query.TIMEOUT:
                raise mine(LogicRefused(STORE_BUSY)) from None
            raise mine(exc) from None
        except Exception as exc:
            raise mine(exc) from None
        if page is None:
            raise mine(LogicRefused(OBJECT_MISSING))
        return [{"id": r.id, "data": dict(r.data)} for r in page.records]

    async def get(object_name: str, record_id: str) -> dict[str, Any] | None:
        try:
            rest = left()
            obj = await object_of(object_name)
            try:
                rid = str(uuid.UUID(str(record_id)))
            except (ValueError, TypeError, AttributeError):
                return None
            rec = await store.get_record(db, obj.id, rid, package_id=package_id, viewer=viewer,
                                         **({} if rest is None else {"budget_s": rest}))
        except LogicRefused:
            raise
        except studio_query.QueryError as exc:
            if budget is not None and exc.code == studio_query.TIMEOUT:
                raise mine(LogicRefused(STORE_BUSY)) from None
            raise mine(exc) from None
        except Exception as exc:
            raise mine(exc) from None
        return None if rec is None else {"id": rec.id, "data": dict(rec.data)}

    return _Reader(read, get)


async def run_module(db: Any, *, module: LogicModule, body: Mapping[str, Any],
                     package_id: str, viewer: Viewer, store: Any = objects_store,
                     budget: Callable[[], float] | None = None) -> Any:
    """Parse *body* with the input model of *module*, then run it. Answers
    what the module returned, unchecked: :func:`apply_proposed_writes` checks it.

    A body that the model refuses is ``bad_input``, with the inputs that
    :func:`input_problems` names (OPM-1e-3). A module that raises
    :class:`~gateway.studio.logic.ModuleRefused` gets its code (OPM-1c). A
    module that raises anything else is ``logic_failed``, and the log holds the
    exception type only. That holds for each other exception type, a
    ``LogicRefused`` and a database error that the module raised itself too.
    Only an error that the reader raised (found by identity in ``own``) passes
    as it is: a database fault of the reader gives 500 and the session rolls
    back. *budget* goes to the reader (see :func:`_reader`)."""
    try:
        parsed: BaseModel = module.input_model.model_validate(dict(body))
    except ValidationError as exc:
        # OPM-1e-3: name each input that does not fit. No text of pydantic leaves.
        raise LogicRefused(BAD_INPUT, fields=input_problems(exc)) from None
    own: list[BaseException] = []
    reader = _reader(db, package_id=package_id, viewer=viewer, module=module, store=store,
                     own=own, budget=budget)
    try:
        return await module.run(parsed, reader)
    except Exception as exc:
        if any(exc is e for e in own):
            # The reader raised it: a platform refusal or a store error, as it was.
            raise
        if type(exc) is ModuleRefused and exc.code in _logic.MODULE_CODES:
            # OPM-1c: a code of the closed list. The text is the fixed one of the code.
            raise LogicRefused(exc.code) from None
        # Any other error is the module's, whatever its type. Its text and its
        # cause never leave: the log holds the type name only.
        _log.warning("studio.logic.module_failed", module=module.name, error=type(exc).__name__)
        raise LogicRefused(LOGIC_FAILED) from None


def _reply_value(value: Any) -> bool:
    """True for a value that a reply may hold: a bool, or a short str."""
    return type(value) is bool or (type(value) is str and len(value) <= _logic.MAX_REPLY_TEXT)


def unwrap(module: LogicModule, result: Any) -> tuple[Any, dict[str, str | bool]]:
    """Split what *module* returned into its proposed writes and its reply
    (OPM-1e-1). A list has no reply. A :class:`~gateway.studio.logic.ModuleResult`
    gives its writes, unchecked, and its reply, checked: each key must be in
    ``module.reply_keys``, and each value a bool or a str of at most
    ``MAX_REPLY_TEXT`` characters. Each other reply raises ``logic_bad_output``.
    :func:`apply_proposed_writes` checks the writes."""
    if type(result) is not ModuleResult:
        return result, {}
    reply = result.reply
    if not isinstance(reply, Mapping):
        raise LogicRefused(BAD_OUTPUT)
    checked: dict[str, str | bool] = {}
    for key, value in reply.items():
        if type(key) is not str or key not in module.reply_keys or not _reply_value(value):
            raise LogicRefused(BAD_OUTPUT)
        checked[key] = value
    return result.writes, checked


def _shape(module: LogicModule, proposed: Any) -> list[ProposedWrite]:
    """The proposal as a list of checked writes, with no statement. Raises
    :class:`LogicRefused` for each fault of the shape. A
    :class:`~gateway.studio.logic.ModuleResult` gives its writes, after
    :func:`unwrap` checks its reply."""
    proposed, _ = unwrap(module, proposed)
    if not isinstance(proposed, list):
        raise LogicRefused(BAD_OUTPUT)
    if len(proposed) > MAX_WRITES_PER_BATCH:
        raise LogicRefused(TOO_MANY_WRITES)
    for item in proposed:
        if not isinstance(item, ProposedWrite) or not isinstance(item.object, str) \
                or item.op not in _OPS:
            raise LogicRefused(BAD_OUTPUT)
        has_data = isinstance(item.data, Mapping)
        ok_id = isinstance(item.id, str) and bool(item.id)
        well_formed = (
            (item.op == "create" and item.id is None and has_data)
            or (item.op == "update" and ok_id and has_data)
            or (item.op == "delete" and ok_id and not item.data))
        if not well_formed:
            raise LogicRefused(BAD_OUTPUT)
    for item in proposed:
        if (item.object, item.op) not in module.writes:
            raise LogicRefused(UNDECLARED_WRITE)
    return proposed


class _Undo(Exception):
    """Roll the SAVEPOINT of a preview back."""


async def apply_proposed_writes(
    db: Any, *, member: str, package_id: str, module: LogicModule, proposed: Any,
    viewer: Viewer, audit: Callable[[dict[str, Any]], Awaitable[None]],
    detail: Mapping[str, Any], preview: bool = False, store: Any = objects_store,
) -> list[AppliedWrite]:
    """Check *proposed* and apply it as *member*, with ONE ``apply_writes``
    call, all or none. See the module text for the refusals.

    *audit* writes one ``app_audit`` row in the open session. *detail* is the
    base of each row: the action, its ``uses`` and its class. The org comes
    from the bound session and the package from *package_id*, never from the
    proposal. A *preview* rolls the whole batch back, and its rows say
    ``simulated``. Answers one :class:`AppliedWrite` for each write, in order."""
    writes = _shape(module, proposed)
    if not writes:
        return []
    objects: dict[str, Any] = {}
    for name in dict.fromkeys(w.object for w in writes):
        try:
            found = await store.get_object_by_name(db, name, package_id=package_id)
        except objects_store.ObjectStoreError:
            found = None
        if found is None:
            raise LogicRefused(OBJECT_MISSING)
        objects[name] = found
    batch = [objects_store.Write(op=w.op, object_id=objects[w.object].id, record_id=w.id,
                                 data=None if w.op == "delete" else dict(w.data or {}))
             for w in writes]
    answers: list[Any] = []
    change_ids: list[int | None] = []
    try:
        if preview:
            try:
                async with db.begin_nested():
                    answers = await store.apply_writes(
                        db, member, package_id=package_id, writes=batch, viewer=viewer,
                        logic_module=module.name)
                    raise _Undo
            except _Undo:
                pass
        else:
            with objects_store.collect_change_ids() as change_ids:
                answers = await store.apply_writes(
                    db, member, package_id=package_id, writes=batch, viewer=viewer,
                    logic_module=module.name)
    except objects_store.BatchError as exc:
        # The SAVEPOINT of the batch rolled back, so the session is usable.
        raise LogicRefused(RECORD_REFUSED, exc.cause) from None
    except objects_store.ObjectStoreError as exc:
        raise LogicRefused(RECORD_REFUSED, exc) from None
    done: list[AppliedWrite] = []
    if len(change_ids) != len(answers):
        change_ids = [None] * len(answers)  # a fake store, or a preview
    for w, held, answer, change in zip(writes, batch, answers, change_ids, strict=True):
        obj = objects[w.object]
        rid = w.id if w.op == "delete" else getattr(answer, "id", None)
        done.append(AppliedWrite(obj.id, obj.name, w.op, rid,
                                 () if w.op == "delete" else tuple(sorted(held.data or {})),
                                 change))
    for i, item in enumerate(done):
        row: dict[str, Any] = {**detail, "outcome": "simulated" if preview else "ran",
                               "object": item.object_name, "op": item.op, "index": i}
        if preview:
            row["preview"] = True
        if item.record_id is not None and not (preview and item.op == "create"):
            row["record_id"] = item.record_id
        await audit(row)
    return done
