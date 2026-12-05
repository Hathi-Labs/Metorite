"""First-party logic modules of AI Studio (STU-B4a, ``ai_studio.md`` §3.7 layer 3).

A logic module is a typed function in this repository. The catalog serves it
as the action ``logic:<name>`` (class B). It gets one input, reads through a
``reader`` and returns PROPOSED writes. It applies nothing. The platform
applies the proposal in :mod:`gateway.studio.logic.apply`, all or none.

**The contract.**

* :class:`LogicModule` is frozen. ``input_model`` is a pydantic model. The
  door parses the body with it, so the module sees a typed value only.
* ``reads`` names the objects that the module may read. ``writes`` names the
  ``(object, op)`` pairs that it may propose. A proposal outside ``writes`` is
  refused before any write.
* ``run(input, reader)`` is a coroutine. ``reader`` is the ONLY way to read.
  ``reader(object, filter=...)`` is a closure over ``objects_store.query_records``
  and ``reader.get(object, id)`` over ``objects_store.get_record``, in the same
  session, with the viewer of the CALLER (C8a). So a row that the caller cannot
  read never reaches the module. The module receives only the reader, by
  convention. It is first-party code that Metorite engineers review, and it
  runs in process. ⚠️ The reader holds the live session in its closures, so
  this is no isolation boundary. B5 (member-authored code) MUST NOT reuse it
  and needs a process or RPC boundary.
* ``lock`` (OPM-1c): ``"org"`` makes the door take the org lock
  (``objects_store.lock_org``) before the module runs. The lock holds to the end
  of the transaction, so the module reads and the batch writes under it. Such a
  module has a deadline of :data:`LOCK_DEADLINE_S` from the lock. Each read
  gets the time that is left, and a run past it refuses with ``store_busy``.
* ``flag`` (OPM-1c): the name of an org setting, such as ``OPS_APPS_ORGS``.
  An org that the setting leaves out gets ``source_not_open`` at the door, and
  the catalog leaves the module out. ``routes/studio/flags.module_flag_allowed``
  reads it.
* A module refuses an input with :class:`ModuleRefused`, whose code comes from
  the closed list :data:`MODULE_CODES`. Each is a 422 with that code and one
  fixed sentence. Each other exception of a module is ``logic_failed``.
* A validator of ``input_model`` may raise :class:`InputProblem` (OPM-1e-3). It
  names the input that does not fit and gives one sentence for the member.
  The door answers ``bad_input`` with that field and that sentence. Each other
  error of the model keeps a fixed sentence (``apply.py``).
* ``run`` returns a list of :class:`ProposedWrite`, or a :class:`ModuleResult`
  (OPM-1e-1). A result adds a ``reply``: short facts that the door adds to its
  answer. A reply key must be in ``reply_keys``, and a value is a bool or a
  str of at most :data:`MAX_REPLY_TEXT` characters. A reply holds ids and
  names, never a value of a record. ``apply.py`` refuses each other reply with
  ``logic_bad_output``. A key of :data:`RESERVED_REPLY_KEYS` is the door's own,
  so a module cannot declare it.

**The registry** holds ``ops_post_stock`` (WS-OPS OPM-1c), and nothing else.
A test adds its own module with ``monkeypatch.setitem``.

⚠️ A module is in-process, trusted code. It has no sandbox. A module without
``lock`` has no deadline of its own: each read has the deadline of the store.
A member-authored module is B5, on the off-box sandbox. Fence:
``tests/unit/test_studio_logic.py``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel

__all__ = [
    "LOCK_DEADLINE_S",
    "LOCK_ORG",
    "LOGIC_CLASS",
    "MAX_PROBLEM_TEXT",
    "MAX_REPLY_TEXT",
    "MODULES",
    "MODULE_CODES",
    "RESERVED_REPLY_KEYS",
    "InputProblem",
    "LogicModule",
    "ModuleRefused",
    "ModuleResult",
    "ProposedWrite",
    "Reader",
]

#: The class of each logic action. A module writes records, so it is class B,
#: and a call needs a direct proof (B4a) or, later, the member's card (B4b).
LOGIC_CLASS = "B"


@dataclass(frozen=True)
class ProposedWrite:
    """One write that a module proposes. ``op`` is ``create``, ``update`` or
    ``delete``. A create takes ``data`` and no ``id``. An update takes ``id``
    and ``data``. A delete takes ``id`` and no ``data``."""

    object: str
    op: str
    id: str | None = None
    data: Mapping[str, Any] | None = None


#: The longest str value of a reply (OPM-1e-1).
MAX_REPLY_TEXT = 64
#: The keys of the door's own answer of a logic run. A reply never takes one.
RESERVED_REPLY_KEYS = frozenset({"writes", "preview", "simulated"})


@dataclass(frozen=True)
class ModuleResult:
    """What a module returns when it has a reply (OPM-1e-1): the proposed
    *writes*, which may be empty, and the *reply* that the door adds to its
    answer. See the module text for the rules of a reply."""

    writes: list[ProposedWrite]
    reply: Mapping[str, str | bool] = field(default_factory=dict)


#: The one value of ``LogicModule.lock`` (OPM-1c).
LOCK_ORG = "org"
#: The deadline of a module under the org lock, in seconds from the lock (OPM-1c).
LOCK_DEADLINE_S = 2.0

#: The codes that a module may refuse with (OPM-1c). A closed list.
POSTING_TOO_LARGE = "posting_too_large"
BAD_INPUT = "bad_input"
UNKNOWN_ITEM = "unknown_item"
UNKNOWN_LOCATION = "unknown_location"
LOCATION_KIND = "location_kind"
REVERSAL_BLOCKED = "reversal_blocked"
MODULE_CODES = frozenset({POSTING_TOO_LARGE, BAD_INPUT, UNKNOWN_ITEM, UNKNOWN_LOCATION,
                          LOCATION_KIND, REVERSAL_BLOCKED})


class ModuleRefused(Exception):
    """A module refuses its input (OPM-1c). *code* must be in
    :data:`MODULE_CODES`, else the constructor raises ``ValueError`` and the run
    is ``logic_failed``. The door answers 422 with the code and one fixed
    sentence, so a module never chooses the text of an answer."""

    def __init__(self, code: str) -> None:
        if code not in MODULE_CODES:
            raise ValueError("not a module refusal code")
        super().__init__(code)
        self.code = code


#: The longest sentence of an :class:`InputProblem` (OPM-1e-3).
MAX_PROBLEM_TEXT = 120


class InputProblem(ValueError):
    """A validator of an input model refuses one input (OPM-1e-3).

    *field* is the path of the input, from the model that raises it: a key, or
    ``("lines", 0, "rate")`` for an input of one line. *text* is one sentence
    for the member, with the next step. The module author writes it as a fixed
    text. It never holds a value of the input, an id or an internal name.
    ``apply.py`` checks both and keeps the fixed sentence of ``bad_input`` for
    a path or a text that does not fit. Pydantic wraps it as a ``value_error``."""

    def __init__(self, field: tuple[str | int, ...], text: str) -> None:
        super().__init__(text)
        self.field = tuple(field)
        self.text = text


class Reader(Protocol):
    """The reads of one run, as the caller.

    ``reader(object_name, filter=..., sort=..., limit=..., offset=...)`` gives
    one page of the records that the caller may read, as
    ``[{"id": ..., "data": {...}}]``. ``reader.get(object_name, record_id)``
    gives one such record, or None (OPM-1c)."""

    async def __call__(self, object_name: str, *, filter: Any = None, sort: Any = None,
                       limit: Any = None, offset: Any = None) -> list[dict[str, Any]]: ...

    async def get(self, object_name: str, record_id: str) -> dict[str, Any] | None: ...


@dataclass(frozen=True)
class LogicModule:
    """One first-party logic module. See the module text."""

    name: str
    input_model: type[BaseModel]
    reads: frozenset[str]
    writes: frozenset[tuple[str, str]]
    run: Callable[[Any, Reader], Awaitable[list[ProposedWrite] | ModuleResult]]
    title: str | None = None
    #: ``"org"`` or None (OPM-1c). See the module text.
    lock: str | None = None
    #: The name of the org setting that opens the module, or None (OPM-1c).
    flag: str | None = None
    #: The keys that a :class:`ModuleResult` of the module may reply (OPM-1e-1).
    reply_keys: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.lock not in (None, LOCK_ORG):
            raise ValueError("lock is 'org' or None")
        if not isinstance(self.reply_keys, frozenset) \
                or not all(type(k) is str for k in self.reply_keys) \
                or self.reply_keys & RESERVED_REPLY_KEYS:
            raise ValueError("reply_keys is a frozenset of str, with no key of the door")


def _registry() -> dict[str, LogicModule]:
    from gateway.studio.logic import ops_post_stock

    return {ops_post_stock.MODULE.name: ops_post_stock.MODULE}


#: The registry, by name (OPM-1c: ``ops_post_stock`` only).
MODULES: dict[str, LogicModule] = _registry()
