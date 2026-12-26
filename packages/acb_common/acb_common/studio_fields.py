"""The field types of a Studio object, and the one check of each value (WS-STU C1).

Spec: ``project-docs/specs/ai_studio.md`` §3.1 (the types) and the §14 C1 row.

**One module of field types.** :data:`FIELD_TYPES` is the one list. The
manifest validator (``studio_manifest.py``, A2) and the object store
(``gateway/studio/objects_store.py``, C1) import it, and neither keeps a copy.
``tests/unit/test_studio_fields.py`` fails when a second list appears.

**Pure.** No gateway import and no I/O, so A2, the store and PKG-13 can each
import it. ``app_manifests.base`` is one other import, for the app id
pattern of a relation target. ``app_manifests.crm_objects`` is the last, for
the objects of a system package that a relation may name. Both are pure data.

**Two checks.**

* :func:`validate_field_spec` checks the spec of one field: its key, its type,
  ``options``, ``to``, ``many``, ``required``, ``hot`` and ``lines`` (C13,
  with :func:`lines_problem` for the object it names). It answers a list of
  :class:`SpecProblem`, so A2 turns each into a JSON path. :func:`parse_field_spec`
  raises on the first one, for the store.
* :func:`check_value` checks one value of one field, and
  :func:`validate_record` checks a whole record. Each refusal raises
  :class:`FieldError` with the field key and one sentence that names the key.
  A refusal never echoes the value, because a record holds member data.

**Numbers.** A number, a money amount and a coordinate are below 10^15, so a
browser holds each one exactly. A float has no exponent in its text: Postgres
writes ``1e-05`` as ``0.00001``, so a float in exponent form would make the
store's byte count disagree with the CHECK of migration ``studio_objects``.
The skill store of F1 holds the same rule.

**Size caps.** Each cap of a record and of the registry is a constant here.
The migration holds the same numbers, and ``test_studio_objects_r8.py`` proves
that the two agree.
"""

from __future__ import annotations

import json
import math
import re
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, localcontext
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

from acb_common.app_manifests import crm_objects
from acb_common.app_manifests.base import APP_ID_PATTERN

#: The field types of §3.1 and of C14, in camelCase as the genUI node types are.
#: The first sixteen are C1. The next six are C14, and none of them may be hot.
#: The next one, ``autonumber``, is C15a: the store fills it, and a caller never writes it.
#: The last one, ``coded``, is C23a: a code of a code system, as ``{system, code}``.
FIELD_TYPES: tuple[str, ...] = (
    "text", "longText", "number", "money", "date", "datetime", "checkbox",
    "select", "multiSelect", "person", "relation", "file", "url", "email",
    "phone", "geo", "richText", "rating", "duration", "quantity", "percent", "barcode",
    "autonumber", "coded",
)  # fmt: skip

#: C4a-2. What the reader of the change history shows of a field of each type:
#: ``values`` (the old and the new value) or ``drop`` (no key and no value).
#: The store keeps each value. The reader applies this table and the hide list
#: of C8a. Today each type shows its values. A new type needs a decision here,
#: and ``test_studio_record_history_read.py`` fails until it has one.
HISTORY_VALUES = "values"
HISTORY_DROP = "drop"
HISTORY_DECISION: Mapping[str, str] = {
    "text": HISTORY_VALUES, "longText": HISTORY_VALUES, "number": HISTORY_VALUES,
    "money": HISTORY_VALUES, "date": HISTORY_VALUES, "datetime": HISTORY_VALUES,
    "checkbox": HISTORY_VALUES, "select": HISTORY_VALUES, "multiSelect": HISTORY_VALUES,
    "person": HISTORY_VALUES, "relation": HISTORY_VALUES, "file": HISTORY_VALUES,
    "url": HISTORY_VALUES, "email": HISTORY_VALUES, "phone": HISTORY_VALUES,
    "geo": HISTORY_VALUES, "richText": HISTORY_VALUES, "rating": HISTORY_VALUES,
    "duration": HISTORY_VALUES, "quantity": HISTORY_VALUES, "percent": HISTORY_VALUES,
    "barcode": HISTORY_VALUES, "autonumber": HISTORY_VALUES, "coded": HISTORY_VALUES,
}  # fmt: skip

#: The types that a hot field may have. Each maps to one value column of
#: ``studio_record_hot`` (see :func:`hot_value`). C8a adds ``person``, because
#: a row rule (``studio_access.py``) reads the hot row of a person field.
HOT_TYPES: tuple[str, ...] = (
    "text", "select", "number", "money", "date", "datetime", "checkbox", "email", "relation",
    "person",
)  # fmt: skip

#: A field key and an object name: lower-case, a letter first, at most 48.
NAME_PATTERN = r"[a-z][a-z0-9_]{0,47}"
#: A relation to an object of another app: ``<app>.<object>``. Since REL-R4a a
#: target of this shape passes A2 only when it is a core target, an alias, an
#: object of a system package, or a held target (see :func:`off_list_target`).
RELATION_TO_PATTERN = rf"{APP_ID_PATTERN}\.{NAME_PATTERN}"

#: REL-R4a (``ai_studio.md`` §3.1, owner answer of 2026-11-15 on task 3385). The
#: four CRM core targets. They equal the CRM kinds of
#: ``studio_manifest.HOST_RECORD_KINDS``. That module imports this one, so the
#: list cannot be built from it here, and
#: ``test_studio_core_names.py::test_the_crm_targets_equal_the_crm_host_kinds`` holds the
#: two equal.
CORE_CRM_TARGETS: tuple[str, ...] = ("crm.lead", "crm.contact", "crm.company", "crm.deal")
#: The bare core names. They keep the spelling of the owner. A bare name that
#: matches a declared object of the same app means that object (see :func:`core_kind_of`).
CORE_BARE_TARGETS: tuple[str, ...] = ("task", "project", "person")
#: The closed list of the core targets of a relation. A2 refuses every other
#: dotted target.
CORE_RELATION_TARGETS: tuple[str, ...] = (*CORE_CRM_TARGETS, *CORE_BARE_TARGETS)
#: A read-time alias of a core target. No migration changes a stored ``to`` (R6),
#: so an old draft that holds ``crm.account`` saves, publishes and reads as a company.
CORE_TARGET_ALIASES: Mapping[str, str] = MappingProxyType({"crm.account": "crm.company"})
#: WS-OPS OPM-1 (``operations_apps.md`` §5.1, OPS-Q4). A relation may also name a
#: Studio object of a system package, as ``crm.product``. It is no core target:
#: :func:`core_kind_of` gives None for it, so the door gives it no CRM name. The
#: list comes from ``crm_objects.LINK_TARGETS``, the objects of the system
#: manifest that an app may name (CRX 10f-1: not the price), and
#: ``test_studio_core_names.py::test_the_system_objects_equal_the_system_manifests``
#: holds each of them in ``packages_store.SYSTEM_MANIFESTS``.
SYSTEM_OBJECT_TARGETS: tuple[str, ...] = tuple(
    f"{crm_objects.PACKAGE}.{name}" for name in crm_objects.LINK_TARGETS)

# --- the caps ---------------------------------------------------------------

MAX_TEXT_CHARS = 2_000
#: A2's ``MAX_STRING_CHARS``.
MAX_LONG_TEXT_CHARS = 20_000
#: A2's ``MAX_LIST_ITEMS``: the values of one ``many`` field.
MAX_MANY_ITEMS = 500
MAX_OPTIONS = 100
MAX_OPTION_CHARS = 80
MAX_LABEL_CHARS = 120
#: A number, a money amount and a coordinate are below this, in size.
MAX_ABS_NUMBER = 10**15
MAX_ID_CHARS = 64
MAX_URL_CHARS = 2_048
MAX_EMAIL_CHARS = 254
#: The JSON text of one record, in bytes. The CHECK ``studio_records_data_size``.
MAX_RECORD_BYTES = 65_536
#: The registry caps. The store checks each one under the org lock.
MAX_FIELDS_PER_OBJECT = 60
MAX_OBJECTS_PER_PACKAGE = 50
MAX_OBJECTS_PER_ORG = 200
#: C10a. The records of one org, and the JSON text of those records in bytes.
#: The gauge ``studio_org_usage`` counts both, and the store refuses a batch
#: that takes the org past a cap. History rows do not count.
MAX_RECORDS_PER_ORG = 1_000_000
MAX_RECORD_BYTES_PER_ORG = 2 * 1024**3
#: The index budget. The trigger ``studio_object_fields_hot_budget`` holds both.
#: C10c (task 3094, owner 2026-12-01) raised 8 and 24 to 16 and 96 (migration 583).
MAX_HOT_PER_OBJECT = 16
MAX_HOT_PER_ORG = 96
#: A field turns hot on an object of at most this many records (the C2 size).
MAX_HOT_BACKFILL = 50_000
#: C14. A rich text is markdown of at most the long-text size.
MAX_RICH_TEXT_CHARS = MAX_LONG_TEXT_CHARS
#: C14. A rating without ``min`` and ``max`` runs from 1 to 5. A bound is 0 to 100.
DEFAULT_RATING_MIN = 1
DEFAULT_RATING_MAX = 5
MAX_RATING_BOUND = 100
#: C14. A duration is whole seconds, below this (about 317 years).
MAX_DURATION_SECONDS = 10**10
#: C14. A percent is basis points (1% is 100), below this in size.
MAX_PERCENT_BP = 10**9
#: C14. A quantity takes a declared list of units.
MAX_UNITS = 30
MAX_UNIT_CHARS = 20
#: C24a. A quantity holds at most this many conversions to its base unit.
MAX_CONVERSIONS = 30
#: C24a. The flag of a quantity value. It is computed, and never stored.
QUANTITY_FLAGS: tuple[str, ...] = (
    "none", "unchecked", "normal", "low", "high", "critical_low", "critical_high")
#: C14. The barcode formats. EAN-13 has a check digit. Code 128 is printable ASCII.
BARCODE_FORMATS: tuple[str, ...] = ("ean13", "code128", "qr")
MAX_CODE_CHARS = 80
MAX_QR_CHARS = 2_000
#: C15a. An autonumber field: the longest prefix, the pad width and the reset rule.
#: The number is below 10^15, as the CHECK of ``studio_object_counters`` says.
MAX_AUTONUMBER_PREFIX = 12
DEFAULT_AUTONUMBER_PAD = 4
MAX_AUTONUMBER_PAD = 9
AUTONUMBER_RESETS: tuple[str, ...] = ("never", "day")
MAX_AUTONUMBER = 999_999_999_999_999
#: C23a. A coded field names its code system (1 to 32 characters). A code is 1 to 64.
MAX_CODE_SYSTEM_CHARS = 32
MAX_CODED_CHARS = 64
#: The text that ``studio_record_hot.v_text`` holds: the first 256 characters.
#: A btree entry has a size limit, so the side table never holds a long text.
HOT_TEXT_CHARS = 256

#: C14. The parts of a field spec that belong to one type.
SPEC_PARTS: dict[str, tuple[str, ...]] = {
    "rating": ("min", "max"),
    "quantity": ("units", "normal", "critical", "conversions"),
    "barcode": ("format",),
    "autonumber": ("prefix", "pad", "reset"),
    "coded": ("system",),
}

#: D22b-1. The one value of ``fill`` that each type takes. The store fills the
#: field on a create: a ``person`` with the session viewer, a ``datetime`` with
#: the database clock. A caller never writes it.
FILL_KINDS: dict[str, str] = {"person": "author", "datetime": "created"}

#: SHARE-2a. The levels of a field, from the lowest to the highest. A field
#: with no level is ``normal``. ``studio_sensitivity.py`` holds the rules that
#: read more than one field.
NORMAL, PERSONAL, RESTRICTED = "normal", "personal", "restricted"
SENSITIVITIES: tuple[str, ...] = (NORMAL, PERSONAL, RESTRICTED)

#: C14. One sentence for each new type: what a caller sends. ``studio_describe fields``
#: serves them, so a model sends basis points for a percent and not a fraction.
VALUE_SHAPES: dict[str, str] = {
    "richText": f"markdown text, at most {MAX_RICH_TEXT_CHARS} characters, with no HTML tag",
    "rating": "a whole number from the field's min to its max (1 to 5 when it has none)",
    "duration": "whole seconds, as 5400 for 1h 30m",
    "quantity": "{'value': '12.5', 'unit': one of the units of the field}, the value as decimal text. "
                "The value stays {value, unit}. A flag against the field's ranges is computed on read",
    "percent": "basis points as a whole number: 15% is 1500 and 0.5% is 50",
    "barcode": "text in the field's format: ean13 (13 digits, check digit last), code128 or qr",
    "autonumber": "no value: the store fills it with the prefix and the next number, as FV-0042. "
                  "A write that names the field is refused",
    "coded": "{'system': the system of the field, 'code': text of 1 to 64 characters}. "
             "The field names its code system, and the value repeats it. "
             "The code has no space at either end and no control character",
}

_SPEC_KEYS = frozenset({
    "key", "type", "label", "required", "many", "options", "to", "hot",
    "min", "max", "units", "format", "lines", "normal", "critical", "conversions",
    "prefix", "pad", "reset", "system", "fill", "sensitivity",
})

_NAME_RE = re.compile(NAME_PATTERN, re.ASCII)
_RELATION_TO_RE = re.compile(RELATION_TO_PATTERN, re.ASCII)
# `fullmatch` everywhere, and ASCII: Python's `\d` also matches other digits.
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_DATETIME_RE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?"
    r"(?:[Zz]|[+-][0-9]{2}:[0-9]{2})",
    re.ASCII,
)
_CURRENCY_RE = re.compile(r"[A-Z]{3}", re.ASCII)
_UUID_FORM_RE = re.compile(
    r"[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}", re.ASCII)
# C14. A quantity value is a decimal string: no exponent, so no float is stored.
_QUANTITY_RE = re.compile(r"-?[0-9]{1,15}(?:\.[0-9]{1,6})?", re.ASCII)
# C24a. A conversion factor is a positive decimal with at most 6 decimals.
_FACTOR_RE = re.compile(r"[0-9]{1,15}(?:\.[0-9]{1,6})?", re.ASCII)
_EAN13_RE = re.compile(r"[0-9]{13}", re.ASCII)
# C23a. The name of a code system, as ICD-10 or LOINC.
_CODE_SYSTEM_RE = re.compile(rf"[A-Za-z0-9._-]{{1,{MAX_CODE_SYSTEM_CHARS}}}", re.ASCII)
# C15a. The prefix of an autonumber, and the stored value: a prefix then the digits.
# The check of a value is loose on the prefix, because a change of the prefix
# binds new numbers only, so an older record keeps its older prefix.
_AUTONUMBER_PREFIX_RE = re.compile(
    rf"[A-Za-z0-9_./-]{{0,{MAX_AUTONUMBER_PREFIX}}}", re.ASCII)
_AUTONUMBER_VALUE_RE = re.compile(
    rf"[A-Za-z0-9_./-]{{0,{MAX_AUTONUMBER_PREFIX}}}[0-9]{{1,{len(str(MAX_AUTONUMBER))}}}", re.ASCII)
# A tag or a comment in a rich text. The text is markdown, and never HTML.
_RAW_HTML_RE = re.compile(r"<[A-Za-z/!?]")
_PHONE_RE = re.compile(r"\+[1-9][0-9]{7,14}", re.ASCII)
_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", re.ASCII)
#: A simple address check, in the shape of the WHATWG form check, with a dot
#: in the domain.
_EMAIL_RE = re.compile(
    r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+"
    r"@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+",
    re.ASCII,
)


class FieldError(ValueError):
    """One refused field spec or value: the field key and one sentence.

    The sentence names the key, so a model can act on it. It never echoes a
    value of a record.
    """

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


class RecordError(ValueError):
    """A record that the store refuses as a whole: not an object, or too large."""


@dataclass(frozen=True)
class SpecProblem:
    """One problem of a field spec. ``path`` is relative to the field, as
    ``options`` or ``options[2]``. ``got`` is a structure value to echo, or None."""

    path: str
    message: str
    got: str | None = None


@dataclass(frozen=True)
class FieldSpec:
    """One field of an object, after :func:`parse_field_spec`."""

    key: str
    type: str
    label: str | None = None
    required: bool = False
    many: bool = False
    options: tuple[str, ...] | None = None
    to: str | None = None
    hot: bool = False
    #: C14. The bounds of a rating.
    min: int | None = None
    max: int | None = None
    #: C14. The units of a quantity.
    units: tuple[str, ...] | None = None
    #: C24a. The ranges of a quantity, as ``(low, high)`` decimal text in the base
    #: unit (the first unit). None is no range, and a None bound is open.
    normal: tuple[str | None, str | None] | None = None
    critical: tuple[str | None, str | None] | None = None
    #: C24a. ``(from, to, factor)``: a value in ``from`` times ``factor`` is in ``to``,
    #: the base unit.
    conversions: tuple[tuple[str, str, str], ...] | None = None
    #: C14. The format of a barcode.
    format: str | None = None
    #: C13. A lines relation: the key of the relation field of the object ``to``
    #: that names this record. The field holds no value, because its lines are
    #: records of ``to`` (:func:`lines_problem`).
    lines: str | None = None
    #: C15a. The parts of an autonumber: the text before the number, the width
    #: of the number (zero-padded) and when the counter starts again. None
    #: means the default (an empty prefix, 4 digits, ``never``).
    prefix: str | None = None
    pad: int | None = None
    reset: str | None = None
    #: C23a. The code system of a coded field.
    system: str | None = None
    #: D22b-1. What the store fills the field with on a create (:data:`FILL_KINDS`).
    fill: str | None = None
    #: SHARE-2a. The level that a manifest declares, or the level that the store
    #: holds. None means that a manifest says nothing, or that the store holds ``normal``.
    sensitivity: str | None = None

    @property
    def level(self) -> str:
        """SHARE-2a. The level of this field, one of :data:`SENSITIVITIES`."""
        return self.sensitivity or NORMAL

    def stored_spec(self) -> dict[str, Any]:
        """The ``spec`` column: every part but the key, the type and ``hot``,
        which have their own columns."""
        out: dict[str, Any] = {"required": self.required, "many": self.many}
        for name in ("label", "to", "min", "max", "format", "lines", "prefix", "pad", "reset", "system",
                     "fill"):
            if getattr(self, name) is not None:
                out[name] = getattr(self, name)
        if self.options is not None:
            out["options"] = list(self.options)
        if self.units is not None:
            out["units"] = list(self.units)
        if self.normal is not None:
            out["normal"] = {"low": self.normal[0], "high": self.normal[1]}
        if self.critical is not None:
            out["critical"] = {"low": self.critical[0], "high": self.critical[1]}
        if self.conversions is not None:
            out["conversions"] = [
                {"from": a, "to": b, "factor": c} for a, b, c in self.conversions]
        if self.level != NORMAL:  # a normal field keeps the stored spec of before SHARE-2a
            out["sensitivity"] = self.level
        return out


# --- the field spec ---------------------------------------------------------


def storable_text(value: str) -> bool:
    """True when Postgres takes *value* in a text column and in jsonb: no NUL,
    and no lone surrogate (it has no UTF-8 form)."""
    if "\x00" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def is_code_system(value: Any) -> bool:
    """C23a. True when *value* names a code system: 1 to
    :data:`MAX_CODE_SYSTEM_CHARS` characters from ``A-Z a-z 0-9 . _ -``."""
    return isinstance(value, str) and _CODE_SYSTEM_RE.fullmatch(value) is not None


def is_code(value: Any) -> bool:
    """C23a. True when *value* is a code: text of 1 to :data:`MAX_CODED_CHARS`
    characters, with no control character and no space at either end. The
    value check of a coded field and the code list store (C23b) share it."""
    return (isinstance(value, str) and 1 <= len(value) <= MAX_CODED_CHARS
            and storable_text(value)
            and not any(ord(c) < 0x20 or ord(c) == 0x7F for c in value)
            and value == value.strip())


def _type_list() -> str:
    return f"{', '.join(FIELD_TYPES[:-1])} or {FIELD_TYPES[-1]}"


_SELECT_TYPES = ("select", "multiSelect")


def _no_options(kind: str, options: Any) -> bool:
    """A type that is not a select takes no options. An empty list counts as
    no options, because a model often writes ``"options": []``."""
    return kind not in _SELECT_TYPES and (options is None or options == [])


def _check_options(kind: str, options: Any, out: list[SpecProblem]) -> None:
    if kind not in _SELECT_TYPES:
        if not _no_options(kind, options):
            out.append(SpecProblem("options", "Only a select or multiSelect field takes `options`."))
        return
    if not options:
        out.append(SpecProblem("options", "A select field needs at least one option."))
        return
    if not isinstance(options, list):
        out.append(SpecProblem("options", "The options are a list of text."))
        return
    if len(options) > MAX_OPTIONS:
        out.append(SpecProblem("options", f"A select field holds at most {MAX_OPTIONS} options."))
        return
    seen: set[str] = set()
    folded: set[str] = set()
    for i, opt in enumerate(options):
        if (not isinstance(opt, str) or not opt.strip() or len(opt) > MAX_OPTION_CHARS
                or not storable_text(opt)):
            out.append(SpecProblem(
                f"options[{i}]",
                f"Each option is text of 1 to {MAX_OPTION_CHARS} characters, with no NUL."))
        elif opt in seen:
            out.append(SpecProblem(f"options[{i}]", "This option is listed twice. Each must be unique."))
        elif opt.casefold() in folded:
            # "Open" and "open" look the same to a member, who cannot pick one.
            out.append(SpecProblem(
                f"options[{i}]", "This option differs from another only by case. Make it differ."))
        else:
            seen.add(opt)
            folded.add(opt.casefold())


def _check_to(kind: str, to: Any, objects: Collection[str] | None,
              out: list[SpecProblem], held: str | None = None) -> None:
    if kind != "relation":
        if to is not None:
            out.append(SpecProblem("to", "Only a relation field takes `to`."))
        return
    if not to:
        out.append(SpecProblem("to", "A relation field needs a `to` target."))
        return
    if not isinstance(to, str):
        out.append(SpecProblem("to", "A relation target is text."))
        return
    bare = _NAME_RE.fullmatch(to) is not None and (objects is None or to in objects)
    if bare or core_kind_of(to) is not None or to in SYSTEM_OBJECT_TARGETS:
        return
    if held is not None and to == held and off_list_target(to):
        return  # REL-R4a: the stored field holds this target from before the closed list
    # REL-R4a: the list of core targets is closed. Each other dotted target is
    # refused, but an object of a system package (OPM-1) passes.
    out.append(SpecProblem("to", TARGET_REFUSED, to))


#: The A2 refusal of a relation target (REL-R4a). It names each target that A2 takes.
TARGET_REFUSED = (
    "Not a declared object or a core target ("
    + ", ".join((*CORE_RELATION_TARGETS, *CORE_TARGET_ALIASES, *SYSTEM_OBJECT_TARGETS))
    + ").")


def off_list_target(to: Any) -> bool:
    """REL-R4a. True when *to* has the ``<app>.<object>`` shape and A2 takes it
    for no other reason: no core target, no alias and no object of a system
    package. Before REL-R4a, A2 took each such target. A stored app can still
    hold one, so A2 takes it again at the same field when the caller says that
    the stored app holds it (the *held* argument of :func:`validate_field_spec`).
    Pure: it reads no store."""
    return (isinstance(to, str) and _RELATION_TO_RE.fullmatch(to) is not None
            and core_kind_of(to) is None and to not in SYSTEM_OBJECT_TARGETS)


def core_kind_of(to: Any, objects: Collection[str] | None = None) -> str | None:
    """REL-R4a. The core target that the relation target *to* names, or None.

    An alias gives its target, so ``crm.account`` gives ``crm.company``. A bare
    name of :data:`CORE_BARE_TARGETS` that is in *objects* (the declared objects of
    the same app) means that object, so it gives None. Else it is the core target.
    Each other value gives None. Pure: it reads no store."""
    if not isinstance(to, str):
        return None
    target = CORE_TARGET_ALIASES.get(to, to)
    if target not in CORE_RELATION_TARGETS:
        return None
    if target in CORE_BARE_TARGETS and objects is not None and target in objects:
        return None
    return target


def core_record_kind(target: str) -> str:
    """BRAIN-7. The graph node kind of the core target *target*:
    ``crm.company`` gives ``company``, and ``task`` gives ``task``. Pure."""
    return target.rpartition(".")[2]


def core_refs(fields: Sequence[FieldSpec], data: Mapping[str, Any],
              objects: Collection[str]) -> frozenset[str]:
    """BRAIN-7. The core records that the relation fields of *data* name, as
    ``<node kind>:<id>``. *fields* and *data* are what ONE reader may read, so
    a hidden key gives nothing. *objects* are the declared objects of the app
    (:func:`core_kind_of`). An id that is no UUID gives nothing. SHARE-2c: a
    sensitive field gives nothing, also when *data* holds its value. Pure."""
    out: set[str] = set()
    for f in fields:
        plain = f.type == "relation" and f.level == NORMAL
        target = core_kind_of(f.to, objects) if plain else None
        if target is None:
            continue
        raw = data.get(f.key)
        for one in raw if isinstance(raw, list) else [raw]:
            rid = one.get("id") if isinstance(one, Mapping) else None
            try:
                out.add(f"{core_record_kind(target)}:{uuid.UUID(str(rid))}")
            except ValueError:
                continue
    return frozenset(out)


def _int(v: Any) -> bool:
    return type(v) is int


def range_of(raw: Any) -> tuple[str | None, str | None] | None:
    """C24a. A stored range as ``(low, high)``, or None. It runs no check:
    a bound that is not decimal text reads as open."""
    if not isinstance(raw, Mapping):
        return None
    lo, hi = raw.get("low"), raw.get("high")
    return (lo if isinstance(lo, str) and _QUANTITY_RE.fullmatch(lo) else None,
            hi if isinstance(hi, str) and _QUANTITY_RE.fullmatch(hi) else None)


def conversions_of(raw: Any) -> tuple[tuple[str, str, str], ...] | None:
    """C24a. Stored conversions as ``(from, to, factor)`` tuples, or None. It runs
    no check: an item of the wrong shape is dropped."""
    if not isinstance(raw, list):
        return None
    return tuple(
        (c["from"], c["to"], c["factor"]) for c in raw
        if isinstance(c, Mapping) and isinstance(c.get("from"), str)
        and isinstance(c.get("to"), str) and isinstance(c.get("factor"), str))


def _bound(path: str, v: Any, out: list[SpecProblem]) -> Decimal | None:
    if v is None:
        return None
    if not isinstance(v, str) or not _QUANTITY_RE.fullmatch(v):
        out.append(SpecProblem(
            path, "A bound is decimal text with up to 6 decimals and no exponent, or null."))
        return None
    return Decimal(v)


def _check_range(name: str, raw: Any, out: list[SpecProblem]) -> tuple[Decimal | None, Decimal | None]:
    """C24a. One range: an object with ``low`` and ``high``, each decimal text or
    null, and low at most high. Returns the two bounds."""
    if raw is None:
        return None, None
    if not isinstance(raw, Mapping) or not set(raw) <= {"low", "high"}:
        out.append(SpecProblem(name, f"`{name}` is an object with `low` and `high`."))
        return None, None
    lo = _bound(f"{name}.low", raw.get("low"), out)
    hi = _bound(f"{name}.high", raw.get("high"), out)
    if lo is not None and hi is not None and lo > hi:
        out.append(SpecProblem(f"{name}.high", f"`{name}.high` must not be below `{name}.low`."))
    return lo, hi


def _check_conversions(raw: Any, units: list[str], out: list[SpecProblem]) -> None:
    if raw is None:
        return
    if not isinstance(raw, list) or len(raw) > MAX_CONVERSIONS:
        out.append(SpecProblem(
            "conversions", f"`conversions` is a list of at most {MAX_CONVERSIONS} items."))
        return
    base = units[0] if units else None
    pairs: set[tuple[str, str]] = set()
    for i, c in enumerate(raw):
        at = f"conversions[{i}]"
        if not isinstance(c, Mapping) or set(c) != {"from", "to", "factor"}:
            out.append(SpecProblem(at, "A conversion is an object with `from`, `to` and `factor`."))
            continue
        a, b, fac = c["from"], c["to"], c["factor"]
        if not isinstance(a, str) or a not in units:
            out.append(SpecProblem(f"{at}.from", "`from` must be one of the `units`."))
            continue
        if not isinstance(b, str) or b not in units:
            out.append(SpecProblem(f"{at}.to", "`to` must be one of the `units`."))
            continue
        if (b, a) in pairs:
            out.append(SpecProblem(at, "A conversion and its inverse are both listed. List one."))
        elif b != base:
            out.append(SpecProblem(
                f"{at}.to", "`to` must be the base unit, the first of `units`. A chain is not allowed."))
        elif a == b:
            out.append(SpecProblem(at, "`from` and `to` must differ."))
        elif (a, b) in pairs:
            out.append(SpecProblem(at, "This pair is listed twice."))
        pairs.add((a, b))
        if (not isinstance(fac, str) or not _FACTOR_RE.fullmatch(fac) or Decimal(fac) <= 0):
            out.append(SpecProblem(
                f"{at}.factor", "`factor` is positive decimal text with up to 6 decimals."))


def _check_ranges(spec: Mapping[str, Any], out: list[SpecProblem]) -> None:
    """C24a. ``normal`` and ``critical`` of a quantity, and ``conversions``."""
    n_lo, n_hi = _check_range("normal", spec.get("normal"), out)
    c_lo, c_hi = _check_range("critical", spec.get("critical"), out)
    if c_lo is not None and n_lo is not None and c_lo > n_lo:
        out.append(SpecProblem("critical.low", "`critical.low` must not be above `normal.low`."))
    if c_hi is not None and n_hi is not None and c_hi < n_hi:
        out.append(SpecProblem("critical.high", "`critical.high` must not be below `normal.high`."))
    units = spec.get("units")
    ok = isinstance(units, list) and all(isinstance(u, str) for u in units)
    _check_conversions(spec.get("conversions"), units if ok else [], out)


def _check_autonumber(spec: Mapping[str, Any], out: list[SpecProblem]) -> None:
    """C15a: the ``prefix``, ``pad`` and ``reset`` of an autonumber. Each is optional."""
    prefix, pad, reset = spec.get("prefix"), spec.get("pad"), spec.get("reset")
    if prefix is not None and (
            not isinstance(prefix, str) or _AUTONUMBER_PREFIX_RE.fullmatch(prefix) is None):
        out.append(SpecProblem(
            "prefix", f"`prefix` is 0 to {MAX_AUTONUMBER_PREFIX} characters: letters, "
            "digits and _ . / -."))
    if pad is not None and not (_int(pad) and 1 <= pad <= MAX_AUTONUMBER_PAD):
        out.append(SpecProblem("pad", f"`pad` is a whole number from 1 to {MAX_AUTONUMBER_PAD}."))
    if reset is not None and reset not in AUTONUMBER_RESETS:
        out.append(SpecProblem("reset", f"`reset` is {' or '.join(AUTONUMBER_RESETS)}."))


def _check_part_owners(kind: str, spec: Mapping[str, Any], out: list[SpecProblem]) -> None:
    """Each part of :data:`SPEC_PARTS` belongs to one type."""
    for owner, parts in SPEC_PARTS.items():
        for part in parts:
            if kind != owner and spec.get(part) is not None:
                out.append(SpecProblem(part, f"Only a {owner} field takes `{part}`."))


def _check_extras(kind: str, spec: Mapping[str, Any], out: list[SpecProblem]) -> None:
    """C14: ``min`` and ``max`` of a rating, ``units`` of a quantity and ``format``
    of a barcode. Each belongs to one type. A quantity and a barcode need theirs."""
    _check_part_owners(kind, spec, out)
    if kind == "rating":
        lo, hi = spec.get("min"), spec.get("max")
        for name, v in (("min", lo), ("max", hi)):
            if v is not None and not (_int(v) and 0 <= v <= MAX_RATING_BOUND):
                out.append(SpecProblem(name, f"`{name}` is a whole number from 0 to {MAX_RATING_BOUND}."))
        lo = DEFAULT_RATING_MIN if lo is None else lo
        hi = DEFAULT_RATING_MAX if hi is None else hi
        if _int(lo) and _int(hi) and lo >= hi:
            out.append(SpecProblem("max", "`max` must be more than `min`."))
    elif kind == "quantity":
        units = spec.get("units")
        if not isinstance(units, list) or not units:
            out.append(SpecProblem("units", "A quantity field needs a list of `units`."))
        elif len(units) > MAX_UNITS:
            out.append(SpecProblem("units", f"A quantity field holds at most {MAX_UNITS} units."))
        else:
            seen: set[str] = set()
            for i, u in enumerate(units):
                if (not isinstance(u, str) or not u.strip() or u != u.strip()
                        or len(u) > MAX_UNIT_CHARS or not storable_text(u)):
                    out.append(SpecProblem(
                        f"units[{i}]", f"Each unit is text of 1 to {MAX_UNIT_CHARS} characters, "
                        "with no space at either end."))
                elif u in seen:
                    out.append(SpecProblem(f"units[{i}]", "This unit is listed twice."))
                else:
                    seen.add(u)
        _check_ranges(spec, out)
    elif kind == "autonumber":
        _check_autonumber(spec, out)
    elif kind == "coded":
        system = spec.get("system")
        if not isinstance(system, str) or not _CODE_SYSTEM_RE.fullmatch(system):
            out.append(SpecProblem(
                "system", f"A coded field needs a `system`: 1 to {MAX_CODE_SYSTEM_CHARS} "
                "characters from letters, digits and . _ -."))
    elif kind == "barcode" and spec.get("format") not in BARCODE_FORMATS:
        out.append(SpecProblem(
            "format", f"A barcode field needs a `format`: {', '.join(BARCODE_FORMATS)}."))


def _check_fill(kind: str, spec: Mapping[str, Any], out: list[SpecProblem]) -> None:
    """D22b-1. ``fill`` names what the store writes on a create. A ``person``
    takes ``author`` and a ``datetime`` takes ``created``. The store fills the
    field, so it is never required and never a list."""
    fill = spec.get("fill")
    if fill is None:
        return
    if FILL_KINDS.get(kind) != fill:
        out.append(SpecProblem(
            "fill", 'Only a person field takes `"fill": "author"`, and only a datetime field '
            'takes `"fill": "created"`.'))
        return
    for flag in ("required", "many"):
        if spec.get(flag) is True:
            out.append(SpecProblem(
                flag, f"A filled field takes no `{flag}`. The store fills it."))


def _check_sensitivity(kind: str, spec: Mapping[str, Any], out: list[SpecProblem]) -> None:
    """SHARE-2a. The level of a field, and the two fields that take none. The GET
    of a file has no proof of its surface, and a lines field holds no value."""
    level = spec.get("sensitivity")
    if level is None:
        return
    if level not in SENSITIVITIES:
        out.append(SpecProblem("sensitivity", f"`sensitivity` is {', '.join(SENSITIVITIES)}."))
    elif level != NORMAL and kind == "file":
        out.append(SpecProblem("sensitivity", "A file field takes no `sensitivity`. Remove it."))
    elif level != NORMAL and spec.get("lines") is not None:
        out.append(SpecProblem("sensitivity", "A lines field takes no `sensitivity`. Remove it."))


def _check_flags(kind: str, spec: Mapping[str, Any], out: list[SpecProblem]) -> None:
    for flag in ("required", "many", "hot"):
        value = spec.get(flag, False)
        if value is not None and type(value) is not bool:
            out.append(SpecProblem(flag, f"`{flag}` is true or false."))
    many = spec.get("many") is True
    if many and kind in ("multiSelect", "checkbox"):
        out.append(SpecProblem(
            "many", f"A {kind} field takes no `many`, because it holds one value or one list."))
    if kind == "autonumber":
        # C15a. The store fills the field, so it is never required, never a list.
        for flag in ("required", "many"):
            if spec.get(flag) is True:
                out.append(SpecProblem(
                    flag, f"An autonumber field takes no `{flag}`. The store fills it."))
    if spec.get("hot") is True:
        problem = _hot_problem(kind, many)
        if problem is not None:
            out.append(problem)


def _hot_problem(kind: str, many: bool) -> SpecProblem | None:
    """The one rule of a hot field: a type of :data:`HOT_TYPES`, and no ``many``."""
    if kind not in HOT_TYPES:
        return SpecProblem("hot", f"This field type cannot be hot. Use {', '.join(HOT_TYPES)}.", kind)
    if many:
        return SpecProblem("hot", "A field with `many` cannot be hot.")
    return None


def _check_lines(kind: str, spec: Mapping[str, Any], out: list[SpecProblem]) -> None:
    """C13. A lines relation names an object of this app and the field of it
    that points back. It holds no value, so it takes no ``many``, ``hot`` or
    ``required``. :func:`lines_problem` checks the object that it names."""
    lines = spec.get("lines")
    if lines is None:
        return
    if kind != "relation":
        out.append(SpecProblem("lines", "Only a relation field takes `lines`."))
        return
    if not isinstance(lines, str) or not _NAME_RE.fullmatch(lines):
        out.append(SpecProblem(
            "lines", "`lines` is the key of the field of the line object that names this one."))
    to = spec.get("to")
    if isinstance(to, str) and "." in to:
        out.append(SpecProblem("to", "A lines relation names an object of this app by its name."))
    if any(spec.get(flag) is True for flag in ("many", "hot", "required")):
        out.append(SpecProblem(
            "lines", "A lines relation takes no `many`, `hot` or `required`. It holds no value."))


def lines_problem(parent: str, field: FieldSpec, child: str | None,
                  child_fields: Sequence[FieldSpec] | None) -> str | None:
    """The one fit rule of the lines relation *field* of the object *parent*
    (C13), or None. *child* is the object that ``field.to`` names, and
    *child_fields* its fields. None means that the app holds no such object.

    The field ``field.lines`` of the child is one relation to *parent*, by
    its bare name, and it is not a lines relation itself. A2 and the store
    each call this rule, and neither keeps a copy."""
    if child is None or child_fields is None:
        return f"`{field.to}` is not an object of this app."
    if child == parent:
        return "A lines relation names another object, not its own."
    via = next((f for f in child_fields if f.key == field.lines), None)
    if via is None:
        return f"`{field.lines}` is not a field of `{child}`."
    if via.type != "relation" or via.many or via.lines is not None or via.to != parent:
        return f"Field `{via.key}` of `{child}` must be one relation to `{parent}`, by its name."
    return None


#: D22b-1. The four fields of a notes object, by key: the type, and the parts
#: that each must hold. :func:`notes_problem` holds the rule.
NOTES_FIELDS: dict[str, tuple[str, dict[str, Any]]] = {
    "on": ("relation", {"hot": True, "required": True, "many": False, "lines": None}),
    "body": ("longText", {"required": True, "many": False}),
    "author": ("person", {"hot": True, "fill": "author", "many": False}),
    "at": ("datetime", {"hot": True, "fill": "created", "many": False}),
}


def notes_problem(parent: str, fields: Sequence[FieldSpec]) -> str | None:
    """The one shape rule of a notes object (D22b-1), or None. *parent* is the
    object that ``notes_of`` names, and *fields* the parsed fields of the notes
    object. It holds exactly the four fields of :data:`NOTES_FIELDS`, and
    ``on`` is a relation to *parent* by its bare name. A2 calls it."""
    by_key = {f.key: f for f in fields}
    if set(by_key) != set(NOTES_FIELDS) or len(fields) != len(NOTES_FIELDS):
        return ("A notes object holds exactly four fields: `on`, `body`, `author` and `at`. "
                "Remove each other field.")
    for key, (kind, parts) in NOTES_FIELDS.items():
        f = by_key[key]
        if f.type != kind or any(getattr(f, name) != want for name, want in parts.items()):
            return f"Field `{key}` of a notes object must be {_NOTES_TEXT[key]}."
    if by_key["on"].to != parent:
        return f"Field `on` of a notes object must name `{parent}` by its name."
    return None


_NOTES_TEXT = {
    "on": "a required hot relation to the parent, with no `many` and no `lines`",
    "body": "a required longText, with no `many`",
    "author": 'a hot person with `"fill": "author"`',
    "at": 'a hot datetime with `"fill": "created"`',
}


def filled_fields(fields: Sequence[FieldSpec]) -> list[FieldSpec]:
    """D22b-1. The fields of *fields* that the store fills, in order."""
    return [f for f in fields if f.fill is not None]


def notes_parent(fields: Sequence[FieldSpec]) -> str | None:
    """D22b-1. The parent object of a stored notes object, or None. A2 lets
    only a notes object hold a filled field, and a publish cannot change
    ``fill``. So an object with a filled field is a notes object, and the
    ``to`` of its ``on`` relation is its parent. The store reads it, so it
    needs no column of its own. None also for a filled object whose ``on``
    is not a bare relation, which A2 never lets through."""
    if not filled_fields(fields):
        return None
    on = next((f for f in fields if f.key == "on"), None)
    if on is None or on.type != "relation" or not isinstance(on.to, str) or "." in on.to:
        return None
    return on.to


def check_can_be_hot(field: FieldSpec) -> None:
    """Raise :class:`FieldError` when *field* cannot turn hot. The store calls it
    when a stored field turns hot, so no other rule of the spec runs again."""
    problem = _hot_problem(field.type, field.many)
    if problem is not None:
        raise FieldError(field.key, f"Field `{field.key}` (`hot`): {problem.message}")
    if field.level == RESTRICTED:  # SHARE-2a: a restricted value has no copy in the index
        raise FieldError(field.key, f"Field `{field.key}` (`hot`): A restricted field cannot be hot.")


def validate_field_spec(spec: Mapping[str, Any], *,
                        objects: Collection[str] | None = None,
                        held: str | None = None) -> list[SpecProblem]:
    """Every problem of one field spec. An empty list means the spec is valid.

    *objects* is the set of object names that a bare ``to`` may name. With
    None, a bare name passes on its shape alone. A core target of
    :data:`CORE_RELATION_TARGETS`, an alias of :data:`CORE_TARGET_ALIASES` and
    an object of :data:`SYSTEM_OBJECT_TARGETS` always pass. Each other dotted
    ``to`` is refused (REL-R4a).

    *held* is the ``to`` that the stored app holds at the same field, or None.
    A ``to`` equal to it passes when :func:`off_list_target` holds for it. So
    an app that was stored before the closed list can be saved and published
    again, and a new field or a changed ``to`` still gets the refusal.
    """
    out: list[SpecProblem] = []
    if not isinstance(spec, Mapping):
        return [SpecProblem("", "A field is an object with a key and a type.")]
    for extra in sorted(str(k) for k in spec if k not in _SPEC_KEYS):
        out.append(SpecProblem(extra, "This is not a key of a field. Remove it.", extra))
    key = spec.get("key")
    if not isinstance(key, str) or not _NAME_RE.fullmatch(key):
        out.append(SpecProblem(
            "key", "A field key is lower-case letters, digits and _, a letter first, at most 48."))
    kind = spec.get("type")
    if not isinstance(kind, str) or kind not in FIELD_TYPES:
        out.append(SpecProblem("type", f"Field type is unknown. Use {_type_list()}."))
        return out
    label = spec.get("label")
    if label is not None and (not isinstance(label, str) or len(label) > MAX_LABEL_CHARS
                              or not storable_text(label)):
        out.append(SpecProblem("label", f"A label is text of at most {MAX_LABEL_CHARS} characters."))
    _check_options(kind, spec.get("options"), out)
    _check_to(kind, spec.get("to"), objects, out, held)
    _check_extras(kind, spec, out)
    _check_flags(kind, spec, out)
    _check_lines(kind, spec, out)
    _check_fill(kind, spec, out)
    _check_sensitivity(kind, spec, out)
    return out


def _safe_key(key: Any) -> str:
    """The key to name in a refusal: the key when it has the key shape, else ``?``."""
    return key if isinstance(key, str) and _NAME_RE.fullmatch(key) else "?"


def parse_field_spec(spec: Mapping[str, Any], *,
                     objects: Collection[str] | None = None,
                     held: str | None = None) -> FieldSpec:
    """One field spec as a :class:`FieldSpec`. Raises :class:`FieldError` on the
    first problem of :func:`validate_field_spec`. *held* is as there."""
    problems = validate_field_spec(spec, objects=objects, held=held)
    if problems:
        key = _safe_key(spec.get("key") if isinstance(spec, Mapping) else None)
        p = problems[0]
        where = f" (`{p.path}`)" if p.path else ""
        raise FieldError(key, f"Field `{key}`{where}: {p.message}")
    options = spec.get("options")
    return FieldSpec(
        key=spec["key"], type=spec["type"], label=spec.get("label"),
        required=spec.get("required") is True, many=spec.get("many") is True,
        options=None if _no_options(spec["type"], options) else tuple(options),
        to=spec.get("to"), hot=spec.get("hot") is True,
        min=spec.get("min"), max=spec.get("max"),
        units=tuple(spec["units"]) if isinstance(spec.get("units"), list) else None,
        normal=range_of(spec.get("normal")), critical=range_of(spec.get("critical")),
        conversions=conversions_of(spec.get("conversions")),
        format=spec.get("format"), lines=spec.get("lines"),
        prefix=spec.get("prefix"), pad=spec.get("pad"), reset=spec.get("reset"),
        system=spec.get("system"), fill=spec.get("fill"), sensitivity=spec.get("sensitivity"))


def stored_level(raw: Any) -> str | None:
    """SHARE-2a. The level of a stored spec. ⚠️ It fails closed: a value that this
    code does not know reads as ``restricted``."""
    if raw is None or raw == NORMAL:
        return None
    return raw if raw in SENSITIVITIES else RESTRICTED


def stored_field(key: str, kind: str, spec: Mapping[str, Any], hot: bool) -> FieldSpec:
    """A :class:`FieldSpec` from the columns of one ``studio_object_fields`` row.

    ⚠️ It runs no authoring check. A rule that a later slice makes stricter
    binds a new spec only, so an object stored before that rule still reads and
    writes. The CHECKs of the table hold the stored facts: the key, the type
    and the hot type.
    """
    options = spec.get("options")
    return FieldSpec(
        key=key, type=kind,
        label=spec.get("label") if isinstance(spec.get("label"), str) else None,
        required=spec.get("required") is True, many=spec.get("many") is True,
        options=tuple(options) if isinstance(options, list) else None,
        to=spec.get("to") if isinstance(spec.get("to"), str) else None,
        hot=hot is True,
        min=spec["min"] if _int(spec.get("min")) else None,
        max=spec["max"] if _int(spec.get("max")) else None,
        units=tuple(spec["units"]) if isinstance(spec.get("units"), list) else None,
        normal=range_of(spec.get("normal")), critical=range_of(spec.get("critical")),
        conversions=conversions_of(spec.get("conversions")),
        format=spec["format"] if isinstance(spec.get("format"), str) else None,
        lines=spec.get("lines") if isinstance(spec.get("lines"), str) else None,
        prefix=spec["prefix"] if isinstance(spec.get("prefix"), str) else None,
        pad=spec["pad"] if _int(spec.get("pad")) else None,
        reset=spec["reset"] if isinstance(spec.get("reset"), str) else None,
        system=spec["system"] if isinstance(spec.get("system"), str) else None,
        fill=spec["fill"] if spec.get("fill") in FILL_KINDS.values() else None,
        sensitivity=stored_level(spec.get("sensitivity")))


# --- the values -------------------------------------------------------------


def _plain_number(value: Any) -> bool:
    """A whole number or a float, not a bool, below 10^15 in size. A float is
    finite and its text has no exponent, so Postgres writes the same digits."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    if isinstance(value, float) and (not math.isfinite(value) or "e" in float.__repr__(value)):
        return False
    return abs(value) < MAX_ABS_NUMBER


def _text(f: FieldSpec, v: Any, limit: int) -> str:
    if not isinstance(v, str) or len(v) > limit:
        raise FieldError(f.key, f"Field `{f.key}` takes text of at most {limit} characters.")
    if not storable_text(v):
        raise FieldError(f.key, f"Field `{f.key}` holds a NUL or a broken character. Remove it.")
    return v


def _number(f: FieldSpec, v: Any) -> int | float:
    if not _plain_number(v):
        raise FieldError(
            f.key, f"Field `{f.key}` takes a number below 10^15, written with no exponent.")
    return v


def _money(f: FieldSpec, v: Any) -> dict[str, Any]:
    if (not isinstance(v, Mapping) or set(v) != {"minor", "currency"}
            or isinstance(v["minor"], bool) or not isinstance(v["minor"], int)
            or abs(v["minor"]) >= MAX_ABS_NUMBER):
        raise FieldError(
            f.key, f'Field `{f.key}` takes {{"minor": <whole number>, "currency": "INR"}}.')
    if not isinstance(v["currency"], str) or not _CURRENCY_RE.fullmatch(v["currency"]):
        raise FieldError(f.key, f"Field `{f.key}` needs a currency of three capital letters, as INR.")
    return {"minor": v["minor"], "currency": v["currency"]}


def _date(f: FieldSpec, v: Any) -> str:
    try:
        if isinstance(v, str) and _DATE_RE.fullmatch(v):
            date.fromisoformat(v)
            return v
    except ValueError:
        pass
    raise FieldError(f.key, f"Field `{f.key}` takes a real date as YYYY-MM-DD.")


def _datetime(f: FieldSpec, v: Any) -> str:
    """RFC 3339 with an offset. Stored in UTC, with a final ``Z``."""
    try:
        if isinstance(v, str) and _DATETIME_RE.fullmatch(v):
            text = v[:-1] + "+00:00" if v[-1] in "Zz" else v
            when = datetime.fromisoformat(text.replace("t", "T"))
            utc = when.astimezone(UTC).replace(tzinfo=None)
            spec = "microseconds" if utc.microsecond else "seconds"
            return utc.isoformat(timespec=spec) + "Z"
    except (ValueError, OverflowError):
        pass
    raise FieldError(
        f.key, f"Field `{f.key}` takes a date and time with an offset, as 1999-12-31T23:59:00+05:30.")


def _checkbox(f: FieldSpec, v: Any) -> bool:
    if type(v) is not bool:
        raise FieldError(f.key, f"Field `{f.key}` takes true or false.")
    return v


def _select(f: FieldSpec, v: Any) -> str:
    if not isinstance(v, str) or v not in (f.options or ()):
        raise FieldError(f.key, f"Field `{f.key}` takes one of its listed options.")
    return v


def _multi_select(f: FieldSpec, v: Any) -> list[str]:
    options = f.options or ()
    if (not isinstance(v, list) or len(v) > MAX_MANY_ITEMS
            or not all(isinstance(x, str) and x in options for x in v)
            or len(set(v)) != len(v)):
        raise FieldError(f.key, f"Field `{f.key}` takes a list of distinct options from its list.")
    return list(v)


def _address(v: Any) -> bool:
    return isinstance(v, str) and len(v) <= MAX_EMAIL_CHARS and _EMAIL_RE.fullmatch(v) is not None


def _person(f: FieldSpec, v: Any) -> str:
    # The member's address as the member records hold it: lower-case. The
    # store does not check the membership, because the door does.
    if not _address(v) or v != v.lower():
        raise FieldError(f.key, f"Field `{f.key}` takes the lower-case email address of a member.")
    return v


def _email(f: FieldSpec, v: Any) -> str:
    if not _address(v):
        raise FieldError(
            f.key, f"Field `{f.key}` takes an email address of at most {MAX_EMAIL_CHARS} characters.")
    return v.lower()


def _relation(f: FieldSpec, v: Any) -> dict[str, str]:
    if (not isinstance(v, Mapping) or set(v) != {"id"} or not isinstance(v["id"], str)
            or not _ID_RE.fullmatch(v["id"])):
        raise FieldError(
            f.key, f'Field `{f.key}` takes {{"id": "<id>"}}, an id of at most {MAX_ID_CHARS} '
            "letters, digits, dots, colons, dashes or underscores.")
    return {"id": v["id"]}


def _file(f: FieldSpec, v: Any) -> dict[str, str]:
    # Only the id shape is checked here, so this module stays pure. The store
    # checks that the id names a `studio_record_files` row of the record (D13b-2).
    try:
        if isinstance(v, Mapping) and set(v) == {"id"} and isinstance(v["id"], str):
            return {"id": str(uuid.UUID(v["id"]))}
    except ValueError:
        pass
    raise FieldError(f.key, f'Field `{f.key}` takes {{"id": "<file uuid>"}}.')


def _url(f: FieldSpec, v: Any) -> str:
    message = f"Field `{f.key}` takes an http or https address of at most {MAX_URL_CHARS} characters."
    if (not isinstance(v, str) or len(v) > MAX_URL_CHARS or not storable_text(v)
            or any(c.isspace() or ord(c) < 0x20 or ord(c) == 0x7F for c in v)):
        raise FieldError(f.key, message)
    try:
        parts = urlsplit(v)
        _ = parts.port  # a bad port raises here
    except ValueError:
        raise FieldError(f.key, message) from None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise FieldError(f.key, message)
    if parts.username is not None or parts.password is not None:
        # A credential in a record is a secret that every reader of it sees.
        raise FieldError(
            f.key, f"Field `{f.key}` takes an address with no user name or password in it.")
    return v


def _phone(f: FieldSpec, v: Any) -> str:
    if not isinstance(v, str) or not _PHONE_RE.fullmatch(v):
        raise FieldError(f.key, f"Field `{f.key}` takes a phone number in E.164 form: + then 8 to 15 digits.")
    return v


def _geo(f: FieldSpec, v: Any) -> dict[str, int | float]:
    if (isinstance(v, Mapping) and set(v) == {"lat", "lng"}
            and _plain_number(v["lat"]) and _plain_number(v["lng"])
            and -90 <= v["lat"] <= 90 and -180 <= v["lng"] <= 180):
        return {"lat": v["lat"], "lng": v["lng"]}
    raise FieldError(
        f.key, f'Field `{f.key}` takes {{"lat": <-90 to 90>, "lng": <-180 to 180>}}, with no exponent.')


def _rich_text(f: FieldSpec, v: Any) -> str:
    """Markdown, never HTML. The display draws it through the one markdown seam,
    which makes no element of raw HTML. A tag is refused here, so no other
    reader of the record meets one."""
    text = _text(f, v, MAX_RICH_TEXT_CHARS)
    if _RAW_HTML_RE.search(text):
        raise FieldError(
            f.key, f"Field `{f.key}` takes markdown. A < before a letter reads as a tag. "
            "Put a space after it.")
    return text


def _rating(f: FieldSpec, v: Any) -> int:
    lo = DEFAULT_RATING_MIN if f.min is None else f.min
    hi = DEFAULT_RATING_MAX if f.max is None else f.max
    if not _int(v) or not lo <= v <= hi:
        raise FieldError(f.key, f"Field `{f.key}` takes a whole number from {lo} to {hi}.")
    return v


def _duration(f: FieldSpec, v: Any) -> int:
    if _int(v) and v >= MAX_DURATION_SECONDS:
        raise FieldError(
            f.key, f"Field `{f.key}` takes at most {(MAX_DURATION_SECONDS - 1) // 3600} hours.")
    if not _int(v) or not 0 <= v < MAX_DURATION_SECONDS:
        raise FieldError(
            f.key, f"Field `{f.key}` takes whole seconds, 0 or more and below {MAX_DURATION_SECONDS}.")
    return v


def _quantity(f: FieldSpec, v: Any) -> dict[str, str]:
    if (not isinstance(v, Mapping) or set(v) != {"value", "unit"}
            or not isinstance(v["value"], str) or not _QUANTITY_RE.fullmatch(v["value"])):
        raise FieldError(
            f.key, f'Field `{f.key}` takes {{"value": "<decimal text>", "unit": "<unit>"}}, '
            "with up to 6 decimals and no exponent.")
    if not isinstance(v["unit"], str) or v["unit"] not in (f.units or ()):
        shown = ", ".join((f.units or ())[:10])
        raise FieldError(f.key, f"Field `{f.key}` takes one of its units: {shown}.")
    return {"value": v["value"], "unit": v["unit"]}


def quantity_flag(f: FieldSpec, v: Mapping[str, Any]) -> str:
    """C24a. The flag of one quantity value, one of :data:`QUANTITY_FLAGS`.

    The flag is advice, computed on read and never stored, so a change of a range
    rewrites no data. The value goes to the base unit (the first unit) with exact
    decimals, and then meets the ranges. ``critical`` goes first. A bound is
    inclusive. No range gives ``none``, and a unit with no conversion gives
    ``unchecked``. Nothing rounds before the compare. ``quantity_flag`` in
    ``fieldCheck.ts`` is the twin.
    """
    ranges = [r for r in (f.normal, f.critical) if r is not None and r != (None, None)]
    if not ranges:
        return "none"
    text, unit = v.get("value"), v.get("unit")
    if not isinstance(text, str) or not _QUANTITY_RE.fullmatch(text) or not f.units:
        return "none"
    with localcontext() as ctx:
        ctx.prec = 60
        x = Decimal(text)
        if unit != f.units[0]:
            factor = next((c for a, b, c in (f.conversions or ())
                           if a == unit and b == f.units[0]), None)
            if factor is None or not _FACTOR_RE.fullmatch(factor) or Decimal(factor) <= 0:
                return "unchecked"
            x = x * Decimal(factor)
        c_lo, c_hi = (Decimal(b) if b is not None else None for b in (f.critical or (None, None)))
        n_lo, n_hi = (Decimal(b) if b is not None else None for b in (f.normal or (None, None)))
        if c_lo is not None and x < c_lo:
            return "critical_low"
        if c_hi is not None and x > c_hi:
            return "critical_high"
        if n_lo is not None and x < n_lo:
            return "low"
        if n_hi is not None and x > n_hi:
            return "high"
    return "normal"


def _percent(f: FieldSpec, v: Any) -> int:
    if _int(v) and abs(v) >= MAX_PERCENT_BP:
        raise FieldError(
            f.key, f"Field `{f.key}` takes basis points of at most {MAX_PERCENT_BP - 1} in size.")
    if not _int(v) or abs(v) >= MAX_PERCENT_BP:
        raise FieldError(
            f.key, f"Field `{f.key}` takes basis points as a whole number (1% is 100).")
    return v


def ean13_valid(code: str) -> bool:
    """True when *code* is 13 digits and the last one is the EAN-13 check digit."""
    if _EAN13_RE.fullmatch(code) is None:
        return False
    total = sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(code[:12]))
    return (10 - total % 10) % 10 == int(code[12])


def _barcode(f: FieldSpec, v: Any) -> str:
    fmt = f.format or "qr"
    if fmt == "ean13":
        if not isinstance(v, str) or not ean13_valid(v):
            raise FieldError(
                f.key, f"Field `{f.key}` takes an EAN-13: 13 digits with a correct check digit.")
    elif fmt == "code128":
        if (not isinstance(v, str) or not 1 <= len(v) <= MAX_CODE_CHARS
                or any(not 32 <= ord(c) <= 126 for c in v)):
            raise FieldError(
                f.key, f"Field `{f.key}` takes 1 to {MAX_CODE_CHARS} printable ASCII characters.")
    elif (not isinstance(v, str) or not 1 <= len(v) <= MAX_QR_CHARS or not storable_text(v)
            or any(ord(c) < 0x20 or ord(c) == 0x7F for c in v)):
        raise FieldError(
            f.key, f"Field `{f.key}` takes text of 1 to {MAX_QR_CHARS} characters, "
            "with no control character.")
    return v


def _autonumber(f: FieldSpec, v: Any) -> str:
    """C15a. The stored form: a prefix, then the digits of the number. The store
    fills it, so no caller sends it. The check is loose on the prefix and the
    pad, because a change of either binds new numbers only."""
    if not isinstance(v, str) or _AUTONUMBER_VALUE_RE.fullmatch(v) is None:
        raise FieldError(f.key, f"Field `{f.key}` is filled by the store. Write no value for it.")
    return v


def _coded(f: FieldSpec, v: Any) -> dict[str, str]:
    """C23a. ``{system, code}``. The system is the one of the field. The check
    reads no list of codes: a code list is a later slice."""
    shape = (f'Field `{f.key}` takes {{"system": "{f.system}", "code": "<code>"}}, '
             f"with a code of 1 to {MAX_CODED_CHARS} characters.")
    if not isinstance(v, Mapping) or set(v) != {"system", "code"}:
        raise FieldError(f.key, shape)
    if v["system"] != f.system:
        raise FieldError(f.key, f"Field `{f.key}` takes the code system `{f.system}`.")
    code = v["code"]
    if not is_code(code):
        raise FieldError(
            f.key, f"Field `{f.key}` takes a code of 1 to {MAX_CODED_CHARS} characters, "
            "with no control character and no space at either end.")
    return {"system": v["system"], "code": code}


def autonumber_pad(field: FieldSpec) -> int:
    """The width of the number of an autonumber field."""
    return DEFAULT_AUTONUMBER_PAD if field.pad is None else field.pad


def autonumber_reset(field: FieldSpec) -> str:
    """When the counter of an autonumber field starts again: ``never`` or ``day``."""
    return field.reset or "never"


def autonumber_text(field: FieldSpec, number: int) -> str:
    """The stored value of *number*: the prefix, then the number with zeros on
    the left up to the pad. A wider number keeps all its digits."""
    return f"{field.prefix or ''}{number:0{autonumber_pad(field)}d}"


def autonumber_fields(fields: Sequence[FieldSpec]) -> list[FieldSpec]:
    """The autonumber fields of *fields*, in order."""
    return [f for f in fields if f.type == "autonumber"]


_CHECKS: dict[str, Any] = {
    "text": lambda f, v: _text(f, v, MAX_TEXT_CHARS),
    "longText": lambda f, v: _text(f, v, MAX_LONG_TEXT_CHARS),
    "number": _number,
    "money": _money,
    "date": _date,
    "datetime": _datetime,
    "checkbox": _checkbox,
    "select": _select,
    "multiSelect": _multi_select,
    "person": _person,
    "relation": _relation,
    "file": _file,
    "url": _url,
    "email": _email,
    "phone": _phone,
    "geo": _geo,
    "richText": _rich_text,
    "rating": _rating,
    "duration": _duration,
    "quantity": _quantity,
    "percent": _percent,
    "barcode": _barcode,
    "autonumber": _autonumber,
    "coded": _coded,
}
assert tuple(_CHECKS) == FIELD_TYPES, "each field type has one check"


def _no_line_value(field: FieldSpec) -> FieldError:
    return FieldError(field.key, f"Field `{field.key}` holds no value. Its lines are records "
                      f"of `{field.to}`, and the door saves them with this record.")


def is_blank(v: Any) -> bool:
    """True for no value, a text of only spaces, and an empty list."""
    return v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, list) and not v)


def check_value(field: FieldSpec, value: Any) -> Any:
    """One value of *field*, as the store keeps it. Raises :class:`FieldError`.

    A ``many`` field takes a list of at most :data:`MAX_MANY_ITEMS` values.
    The answer is normalized: an email in lower case, a datetime in UTC.
    A lines relation (C13) takes no value.
    """
    if field.lines is not None:
        raise _no_line_value(field)
    check = _CHECKS[field.type]
    if field.many:
        if not isinstance(value, list) or len(value) > MAX_MANY_ITEMS:
            raise FieldError(
                field.key, f"Field `{field.key}` takes a list of at most {MAX_MANY_ITEMS} values.")
        if any(v is None for v in value):
            raise FieldError(field.key, f"Field `{field.key}` holds an empty value in its list.")
        return [check(field, v) for v in value]
    return check(field, value)


def drop_blank_texts(fields: Sequence[FieldSpec], data: Any) -> Any:
    """The data of a CREATE with each blank text of an optional field left out (task 6674).

    A form gives "" for each empty input, and a phone or an email refuses "" (round 5 of the Studio build eval:
    three apps could not save a customer or a quote with no phone). On a create no value is stored yet, so a blank
    text means "no value" and the key drops before any rule reads it: the key counts as not sent. A required field
    and a sensitive field (SHARE-2b: a write to it needs the right, whatever the value) keep their "" and refuse it
    as before. An update does not use this: its changes merge over the stored record,
    and a blank that is stored or sent keeps today's rules. Data that is not a mapping comes back as it is.
    """
    if not isinstance(data, Mapping):
        return data
    # A sensitive field (SHARE-2b) keeps its "": a write to it needs the right, whatever the value.
    optional = {f.key for f in fields if not f.required and f.lines is None and f.level == NORMAL}
    return {k: v for k, v in data.items()
            if not (k in optional and isinstance(v, str) and not v.strip())}


def drop_unsaveable_blanks(fields: Sequence[FieldSpec], changes: Any) -> Any:
    """The changes of an UPDATE with each blank text that its field cannot hold left out (task 6685).

    A Mira edit screen resends every field, so a record with no email sends ``email: ""`` on each save, and the
    type of an email refuses "" (round 5: quote-builder could not save any edit of a quote with no email). Such a
    blank is NO CHANGE: the key drops, so the stored value stays and no rule reads a write to it. It never clears a
    stored value (send None to clear), so a screen that did not load a field cannot wipe it. A text field holds ""
    and keeps today's rule (a blanked note clears it). A required field, a lines field and a sensitive field
    (SHARE-2b) keep their "" and today's refusal. Data that is not a mapping comes back as it is.
    """
    if not isinstance(changes, Mapping):
        return changes
    by_key = {f.key: f for f in fields}
    out: dict[str, Any] = {}
    for key, value in changes.items():
        f = by_key.get(key)
        if (f is not None and isinstance(value, str) and not value.strip() and not f.required and not f.many
                and f.lines is None and f.level == NORMAL):
            try:
                check_value(f, value)
            except FieldError:
                continue
        out[key] = value
    return out


def validate_record(fields: Sequence[FieldSpec], data: Any) -> dict[str, Any]:
    """The whole record *data* as the store keeps it, in the order of *fields*.

    A key that is not a field is refused. A required field must hold a value
    that is not empty. A ``None`` value means "no value", and the answer
    drops it. A lines relation (C13) holds no value, so its key is refused.
    Raises :class:`FieldError` or :class:`RecordError`.
    """
    if not isinstance(data, Mapping):
        raise RecordError("A record is a JSON object of field values.")
    by_key = {f.key: f for f in fields}
    for key in data:
        if key not in by_key:
            safe = _safe_key(key)
            raise FieldError(safe, f"Field `{safe}` is not a field of this object.")
    out: dict[str, Any] = {}
    for f in fields:
        value = data.get(f.key)
        if f.lines is not None:
            if f.key in data:
                raise _no_line_value(f)
            continue
        if is_blank(value):
            if f.required:
                raise FieldError(f.key, f"Field `{f.key}` is required.")
            if value is None:
                continue
        out[f.key] = check_value(f, value)
    return out


def record_json(data: Mapping[str, Any]) -> str:
    """The JSON text of a checked record, at most :data:`MAX_RECORD_BYTES` bytes.

    The separators are those of the jsonb text form. :func:`check_value`
    refused each value that Postgres writes longer, so this count is the
    count of the CHECK ``studio_records_data_size``.
    """
    encoded = json.dumps(dict(data), ensure_ascii=False, allow_nan=False)
    if len(encoded.encode("utf-8")) > MAX_RECORD_BYTES:
        raise RecordError(
            f"A record holds at most {MAX_RECORD_BYTES} bytes of JSON. Shorten a long value.")
    return encoded


#: Fix round 4 (C8a rule 18). The most bytes that one character takes in the
#: JSON of a record: ``json.dumps`` writes a control character as ``\u0001``.
_MAX_CHAR_BYTES = 6
#: The longest JSON of one plain number below 10^15 with no exponent, with room.
_MAX_NUMBER_BYTES = 32
#: The longest number of a quantity (``_QUANTITY_RE``): a sign, 15 digits, a dot and 6 decimals.
_MAX_QUANTITY_CHARS = 23


def entry_bytes(key: str, value: Any) -> int:
    """The bytes that the pair *key* and *value* adds to the JSON of a record,
    with its separator. The JSON of a record that holds at least one pair takes
    the sum over its pairs, in the form of :func:`record_json`."""
    return len(json.dumps({key: value}, ensure_ascii=False, allow_nan=False).encode("utf-8"))


def _max_value_bytes(field: FieldSpec) -> int:
    """The most bytes of the JSON of one value of *field*. A type with no bound
    here gets the whole record (it fails closed).

    SHARE-1h: a bound is the widest value of the type. It does not follow
    ``min``, ``max``, ``units`` or ``format``, because a stored value can come from
    an older version of the field. ⚠️ ``select`` and ``multiSelect`` still follow the
    options of today."""
    kind = field.type
    chars = {"text": MAX_TEXT_CHARS, "longText": MAX_LONG_TEXT_CHARS, "url": MAX_URL_CHARS,
             "richText": MAX_RICH_TEXT_CHARS, "barcode": MAX_QR_CHARS}
    if kind in chars:
        return 2 + chars[kind] * _MAX_CHAR_BYTES
    fixed = {"number": _MAX_NUMBER_BYTES, "money": 32 + _MAX_NUMBER_BYTES,
             "geo": 32 + 2 * _MAX_NUMBER_BYTES, "date": 16, "datetime": 40, "checkbox": 5,
             "person": 2 + MAX_EMAIL_CHARS, "email": 2 + MAX_EMAIL_CHARS,
             "relation": 16 + MAX_ID_CHARS, "file": 16 + MAX_ID_CHARS, "phone": 24,
             "autonumber": 2 + MAX_AUTONUMBER_PREFIX + len(str(MAX_AUTONUMBER)),
             "coded": 40 + MAX_CODE_SYSTEM_CHARS + MAX_CODED_CHARS * _MAX_CHAR_BYTES,
             "rating": _MAX_NUMBER_BYTES, "duration": _MAX_NUMBER_BYTES,
             "percent": _MAX_NUMBER_BYTES,
             "quantity": 40 + _MAX_QUANTITY_CHARS + MAX_UNIT_CHARS * _MAX_CHAR_BYTES}
    if kind in fixed:
        return fixed[kind]
    options = [len(json.dumps(o, ensure_ascii=False).encode("utf-8")) for o in field.options or ()]
    if kind == "select":
        return max(options, default=2)
    if kind == "multiSelect":
        return 2 + sum(o + 2 for o in options)
    return MAX_RECORD_BYTES


def max_entry_bytes(field: FieldSpec) -> int:
    """Fix round 4 (C8a rule 18). The most bytes that a value of *field* can add
    to the JSON of a record, with its key and its separator (:func:`entry_bytes`).
    A lines relation holds no value, so it adds none."""
    if field.lines is not None:
        return 0
    one = _max_value_bytes(field)
    value = 2 + MAX_MANY_ITEMS * (one + 2) if field.many else one
    return len(json.dumps(field.key)) + 4 + value


#: REL-R1. A record title that a relation name carries is cut at this many characters.
MAX_TITLE_CHARS = 160


def title_key_of(fields: Sequence[FieldSpec]) -> str | None:
    """REL-R1. The key of the field that names a record: the first text field
    that holds one value, else the first field. It is the twin of ``titleKeyOf``
    in ``packagePreview.ts``. ``tests/fixtures/studio_title_rule.json`` holds
    the cases that both sides pass."""
    for f in fields:
        if f.type == "text" and not f.many:
            return f.key
    return fields[0].key if fields else None


def record_title(fields: Sequence[FieldSpec], data: Mapping[str, Any]) -> str | None:
    """REL-R1. The words that name a record: the trimmed text of its title
    field, cut at :data:`MAX_TITLE_CHARS`. None when the field holds no text,
    and then the caller falls back to the id, as ``recordTitle`` does.

    SHARE-2b: a sensitive field gives no title, also to a viewer who may read
    it. No other field takes its place, so the id names the record."""
    key = title_key_of(fields)
    if any(f.key == key and f.level != NORMAL for f in fields):
        return None
    value = data.get(key) if key is not None else None
    if isinstance(value, str) and value.strip():
        return value.strip()[:MAX_TITLE_CHARS]
    return None


def relation_key(value: str) -> str:
    """The text that a hot relation row holds for the id *value*. An id of 32 hex
    digits, with or without the four dashes and in any case, gets the one
    lower-case form of a record id, so a child that names its parent in capitals
    still joins it. Any other id stays as it is. The store reads a relation that
    is not hot with the same rule (``_UUID_FORM`` in ``objects_store.py``). The id
    holds at most :data:`MAX_ID_CHARS` characters."""
    return str(uuid.UUID(value)) if _UUID_FORM_RE.fullmatch(value) else value


def hot_value(field: FieldSpec, value: Any) -> dict[str, Any] | None:
    """The ``studio_record_hot`` row of one checked value, or None.

    The keys are ``k`` (the field key), and ``t``, ``n``, ``ts`` and ``b`` for
    the four value columns. Exactly one value column is set. A field that is
    not hot, and a missing value, give None.
    """
    if not field.hot or value is None:
        return None
    row: dict[str, Any] = {"k": field.key, "t": None, "n": None, "ts": None, "b": None}
    kind = field.type
    if kind in ("text", "select", "email"):
        row["t"] = value[:HOT_TEXT_CHARS]
    elif kind == "person":
        # C8a. The whole lower-case address: an address holds at most 254
        # characters, so the row never cuts it, and a row rule compares it whole.
        row["t"] = value
    elif kind == "relation":
        row["t"] = relation_key(value["id"])
    elif kind == "number":
        row["n"] = value
    elif kind == "money":
        row["n"] = value["minor"]
    elif kind == "date":
        row["ts"] = f"{value}T00:00:00Z"
    elif kind == "datetime":
        row["ts"] = value
    elif kind == "checkbox":
        row["b"] = value
    else:  # parse_field_spec refuses `hot` on every other type
        raise FieldError(field.key, f"Field `{field.key}` cannot be hot.")
    return row
