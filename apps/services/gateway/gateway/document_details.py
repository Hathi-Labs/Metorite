"""The company details that a quote or a proposal prints (OI-6a, task 7092).

Spec: ``project-docs/specs/organization_identity.md`` §4a. One admin form holds
the company, its premises, the payment details, the defaults, the columns of a
quote (OI-6b-1, task 7492) and the GSTIN that sells (OI-6b-4, task 7493).

**The store.** The details live in the generic ``org_settings`` table under
:data:`SETTING_KEY`. This module is the ONE module that names the key (fence:
``test_org_document_details.py``). There is no table and no migration:
``org_settings`` is tenant-scoped since migration 234. The logo stays in the
key ``branding``, and nothing here copies it.

Each function takes a session that the caller opened with ``tenant_session()``,
and no function takes an org. Each statement names the bound org beside RLS.
The seam is the one of ``gateway/studio/code_right.py``: a bound session, a row
lock and an ``If-Match`` time.

⚠️ **The details hold a bank account.** Three rules follow, and each has a test:

1. No log line, no audit line and no error text holds a value. The classes
   below hide the values from ``repr``. A caller logs ``type(exc).__name__``
   and never the text of a fault, because SQLAlchemy puts the bound JSON in it.
2. A fault RAISES. Never read this key with ``load_org_setting``: it answers
   the default on a fault, and an empty form that is saved wipes the details.
3. No HTTP route gives the details to a member who is not an admin. The one
   route file is ``routes/document_details.py``. The PDF route of a quote calls
   :func:`printable_details` in this process. Two facts reach a member: the day that a
   new quote ends (:func:`usual_validity_days`), and the state of the GSTIN that sells,
   which a quote keeps for its tax (``quotes._seller_now``).

**The write.** :func:`save_details` takes the whole document. ``if_match`` is the
``updated_at`` of the read that the admin edits, and None means "the read found
no saved details". When the stored row does not agree, :class:`DetailsStale`
raises and nothing is written. So two admins who both open the empty form do not
write over each other.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from acb_common import get_logger
from acb_common.app_manifests.crm_objects import PRICE_CURRENCIES
from sqlalchemy import text

from gateway.places_data import GSTIN_STATES, STATE_NAME

_log = get_logger("gateway.document_details")

#: The key in ``org_settings``. ⚠️ The ONE place that names it.
SETTING_KEY = "document_details"

#: At most this many premises.
MAX_PREMISES = 30
#: How many days a quote stays valid, at most.
MAX_VALIDITY_DAYS = 365
DEFAULT_CURRENCY = "INR"

#: The org of the session, as the RLS policy reads it.
_BOUND_ORG = "CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"

_READ_SQL = (
    "SELECT value, updated_by, updated_at FROM org_settings "
    f"WHERE organization_id = {_BOUND_ORG} AND key = :key"
)

_LOCK_SQL = _READ_SQL + " FOR UPDATE"

#: The first save. It writes nothing when a row exists, so of two first saves
#: at once, one inserts and the other is stale.
_INSERT_SQL = (
    "INSERT INTO org_settings (organization_id, key, value, updated_by, updated_at) "
    f"VALUES ({_BOUND_ORG}, :key, CAST(:value AS JSONB), :by, now()) "
    "ON CONFLICT (organization_id, key) DO NOTHING "
    "RETURNING updated_by, updated_at"
)

_UPDATE_SQL = (
    "UPDATE org_settings SET value = CAST(:value AS JSONB), updated_by = :by, "
    f"updated_at = now() WHERE organization_id = {_BOUND_ORG} AND key = :key "
    "RETURNING updated_by, updated_at"
)


# ── The fields ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class FieldSpec:
    """One text field: its name, the words of a message, and its bounds."""

    name: str
    label: str
    max_chars: int
    #: The field keeps its line breaks.
    lines: bool = False
    #: The one of these words that the field holds. The first is the default.
    picks: tuple[str, ...] = ()
    #: What the field holds when nobody set it, for a field with no picks.
    usual: str = ""

    @property
    def default(self) -> str:
        """What the field holds when nobody set it."""
        return self.picks[0] if self.picks else self.usual


COMPANY_FIELDS = (
    FieldSpec("legal_name", "Legal name", 200),
    FieldSpec("trade_name", "Trade name", 200),
    FieldSpec("gstin", "GSTIN", 15),
    FieldSpec("pan", "PAN", 10),
    FieldSpec("registered_address", "Registered address", 500, lines=True),
    FieldSpec("phone", "Phone", 40),
    FieldSpec("email", "Email", 254),
    FieldSpec("website", "Website", 200),
)
PREMISES_FIELDS = (
    FieldSpec("name", "Name", 120),
    FieldSpec("address", "Address", 500, lines=True),
    FieldSpec("state", "State", 2),
    FieldSpec("gstin", "GSTIN", 15),
)
PAYMENT_FIELDS = (
    FieldSpec("bank_name", "Bank name", 120),
    FieldSpec("account_number", "Account number", 40),
    FieldSpec("ifsc", "IFSC", 11),
    FieldSpec("upi", "UPI ID", 100),
    FieldSpec("payment_terms", "Payment terms", 1000, lines=True),
)
DEFAULTS_FIELDS = (
    FieldSpec("currency", "Currency", 3),
    FieldSpec("warranty", "Warranty", 1000, lines=True),
    FieldSpec("delivery_terms", "Delivery terms", 1000, lines=True),
    FieldSpec("signatory_name", "Name of the signatory", 120),
)
SHOW, HIDE = "show", "hide"
#: The layouts of a quote. ``pdf_render.QUOTE_LOOKS`` holds the sizes of each one.
LAYOUTS = ("standard", "compact", "spacious")
#: The layout of a quote, and the columns that an admin turns on or off. The usual value of a
#: field is its first word, so the pictures are off (OI-6b-5b). The other columns always print. :func:`_stored` writes the group only while a column is off or the layout is not
#: the usual one.
FORMAT_FIELDS = (
    FieldSpec("layout", "Layout of a quote", 10, picks=LAYOUTS),
    FieldSpec("hsn_sac", "HSN/SAC column", 4, picks=(SHOW, HIDE)),
    FieldSpec("unit", "Unit column", 4, picks=(SHOW, HIDE)),
    FieldSpec("discount", "Discount column", 4, picks=(SHOW, HIDE)),
    FieldSpec("picture", "Picture column", 4, picks=(HIDE, SHOW)),
)
NO_GST, CHARGE_GST = "none", "gst"
#: The tax of a quote. ⚠️ Only an admin turns GST on. ``seller_gstin`` names who sells:
#: it is the GSTIN of the company or of one premises, so the row holds no second address.
TAX_FIELDS = (
    FieldSpec("mode", "GST on quotes", 4, picks=(NO_GST, CHARGE_GST)),
    FieldSpec("seller_gstin", "GSTIN that sells", 15),
)
#: The number series of the quotes (OI-6b-3). ``start`` is text, as each field of a group is.
#: ``routes/crm/quotes.py`` gives the numbers, and the details never hold the last one.
NUMBER_FIELDS = (
    FieldSpec("prefix", "Start of the number", 10),
    FieldSpec("start", "First number", 6, usual="1"),
)
#: The one number field. It sits in ``defaults`` and it is an int or null.
VALIDITY = FieldSpec("validity_days", "Validity", 3)

GROUPS: dict[str, tuple[FieldSpec, ...]] = {
    "company": COMPANY_FIELDS,
    "payment": PAYMENT_FIELDS,
    "defaults": DEFAULTS_FIELDS,
    "format": FORMAT_FIELDS,
    "tax": TAX_FIELDS,
    "numbers": NUMBER_FIELDS,
}
#: The groups that came after OI-6a. ⚠️ An older process raises :class:`DetailsCorrupt`
#: for a group that it does not know, so :func:`_stored` leaves a usual one out.
_LATER = ("format", "tax", "numbers")

#: A code that a person can type with spaces, hyphens or small letters.
_CODES = frozenset({"gstin", "pan", "ifsc", "seller_gstin"})
_PAN = re.compile(r"[A-Z]{5}[0-9]{4}[A-Z]")
_IFSC = re.compile(r"[A-Z]{4}0[A-Z0-9]{6}")
#: ⚠️ A prefix never ends with a digit. So two different numbers of a company never read the
#: same after a change of the prefix: "A1" + "0002" and "A" + "10002".
_PREFIX = re.compile(r"[A-Za-z0-9/-]*[A-Za-z/-]")
_START = re.compile(r"[1-9][0-9]{0,5}")

GSTIN_WORDS = ("This is not a valid GSTIN. A GSTIN has 15 letters and digits, "
               "such as 27AAPFU0939F1ZV. Copy it from your GST certificate.")
PAN_WORDS = ("This is not a valid PAN. A PAN has 5 letters, 4 digits and 1 letter, "
             "such as AAPFU0939F.")
IFSC_WORDS = ("This is not a valid IFSC. An IFSC has 4 letters, a zero and 6 letters "
              "or digits, such as SBIN0001234.")

PREFIX_WORDS = ("Use letters, digits, - and / only, and do not end with a digit. "
                "Such as KM- or QTN/26-27/.")
START_WORDS = "Enter a whole number from 1 to 999999."

#: Marks that change how a printed line reads and that a person cannot see: the
#: direction overrides, the zero-width space, the word joiner and the BOM. The
#: two joiners of the Indian scripts (U+200C and U+200D) stay.
_HIDDEN = frozenset([0x200B, 0x200E, 0x200F, 0x2060, 0xFEFF,
                     *range(0x202A, 0x202F), *range(0x2066, 0x206A)])


# ── The errors ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class FieldProblem:
    """One field that the store refuses. *field* is the path in the document,
    such as ``premises.1.gstin``, and *row* is the number that a person reads
    (2 for that path). No part of it holds the value."""

    field: str
    label: str
    message: str
    row: int | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"field": self.field, "label": self.label,
                               "message": self.message}
        if self.row is not None:
            out["row"] = self.row
        return out


class DetailsInvalid(ValueError):
    """The document has a field that the store refuses. :attr:`problems` names
    each one. The text of the error holds no value."""

    def __init__(self, problems: list[FieldProblem]) -> None:
        super().__init__(f"{len(problems)} fields are not valid")
        self.problems = problems


class DetailsShape(ValueError):
    """The body does not have the groups and the fields of the document."""


class DetailsCorrupt(RuntimeError):
    """The stored value does not have the shape of the details."""


class SellerGone(DetailsCorrupt):
    """The stored value is readable, and the GSTIN that sells has no place in it. An admin
    can repair it in the form. For each other :class:`DetailsCorrupt` the form is shut."""


class DetailsStale(RuntimeError):
    """Another admin saved after the read that this write edits.
    :attr:`current` is what is stored now."""

    def __init__(self, current: Details) -> None:
        super().__init__("the details changed since the client read them")
        self.current = current


# ── The document ────────────────────────────────────────────────────────────


def empty_doc() -> dict[str, Any]:
    """The document of an org that saved nothing."""
    doc: dict[str, Any] = {g: {f.name: f.default for f in fields} for g, fields in GROUPS.items()}
    doc["defaults"][VALIDITY.name] = None
    doc["defaults"]["currency"] = DEFAULT_CURRENCY
    doc["premises"] = []
    return doc


@dataclass(frozen=True)
class Details:
    """The details of one org. ``updated_at`` is None when nothing is saved.
    ``repr`` leaves the document out, so a log line never holds it."""

    doc: dict[str, Any] = field(default_factory=empty_doc, repr=False)
    updated_by: str | None = None
    updated_at: str | None = None


@dataclass(frozen=True)
class Saved:
    """What one :func:`save_details` did. *fields* names each field that
    changed, and never its value. *written* is False when nothing changed."""

    details: Details
    fields: tuple[str, ...]
    written: bool


def _plain_line(raw: str) -> str:
    """One line with no control character, no hidden mark and single spaces."""
    kept = "".join(
        " " if unicodedata.category(ch) == "Cc" else ch
        for ch in raw
        if ord(ch) not in _HIDDEN and unicodedata.category(ch) != "Cs"
    )
    return " ".join(kept.split())


def _clean(spec: FieldSpec, raw: str) -> str:
    """The text as the store keeps it. A code loses its spaces and hyphens, and
    its letters go to upper case. Only ASCII text goes to upper case, because
    ``str.upper`` turns some other letters into ASCII ones."""
    if spec.lines:
        return "\n".join(_plain_line(line) for line in raw.splitlines()).strip("\n")
    value = _plain_line(raw)
    if spec.name in _CODES:
        value = value.replace(" ", "").replace("-", "")
        value = value.upper() if value.isascii() else value
    if spec.name == "start" and value.isascii() and value.isdigit():
        value = value.lstrip("0") or "0"
    return value


def _valid_gstin(value: str) -> bool:
    """The one GSTIN rule of the product, ``kb_entities/graph.valid_gstin``. The
    import is lazy, because that module loads the job queue and the mail routes."""
    from gateway.kb_entities.graph import valid_gstin

    return valid_gstin(value)


def _code_problem(spec: FieldSpec, value: str) -> str | None:
    """The words for a code that is not valid, or None."""
    if spec.name == "gstin" and not _valid_gstin(value):
        return GSTIN_WORDS
    if spec.name == "pan" and not _PAN.fullmatch(value):
        return PAN_WORDS
    if spec.name == "prefix" and not _PREFIX.fullmatch(value):
        return PREFIX_WORDS
    if spec.name == "start" and not _START.fullmatch(value):
        return START_WORDS
    if spec.name == "ifsc" and not _IFSC.fullmatch(value):
        return IFSC_WORDS
    if spec.picks and value not in spec.picks:
        return "Choose " + " or ".join(spec.picks) + "."
    if spec.name == "currency" and value not in PRICE_CURRENCIES:
        return "Choose one of " + ", ".join(PRICE_CURRENCIES) + "."
    if spec.name == "state" and value not in STATE_NAME:
        return "Choose a state from the list."
    return None


def clean_field(spec: FieldSpec, raw: str) -> tuple[str, str | None]:
    """The text as a store keeps it, and the words for a person when it is not
    valid, or None. The addresses of a quote use it too (``routes/crm/quotes.py``),
    so the product has one GSTIN rule and one text rule."""
    value = _clean(spec, raw)
    words = _code_problem(spec, value) if value else None
    if words is None and len(value) > spec.max_chars:
        words = f"This is too long. Use at most {spec.max_chars} characters."
    return value, words


def _group(raw: Any, specs: tuple[FieldSpec, ...], path: str, problems: list[FieldProblem],
           *, row: int | None = None, extra: frozenset[str] = frozenset()) -> dict[str, Any]:
    """One group, cleaned. Each bad field adds to *problems*. A key that is
    missing or unknown is :class:`DetailsShape`: a save replaces the whole
    document, so a client that forgets the bank must not wipe it."""
    if not isinstance(raw, Mapping) or set(raw) != {s.name for s in specs} | extra:
        raise DetailsShape(f"{path} does not have the fields of the form")
    out: dict[str, Any] = {}
    for spec in specs:
        if not isinstance(raw[spec.name], str):
            raise DetailsShape(f"{path}.{spec.name} is not text")
        value, words = clean_field(spec, raw[spec.name])
        if words is not None:
            problems.append(FieldProblem(f"{path}.{spec.name}", spec.label, words, row))
        out[spec.name] = value or spec.default
    return out


def _state_problem(premises: Mapping[str, Any], path: str, row: int) -> FieldProblem | None:
    """The state of a premises agrees with the first two digits of its GSTIN.
    The code 97 (the other territory) names no state, so it agrees with each."""
    expected = GSTIN_STATES.get(premises["gstin"][:2])
    if expected is None or premises["state"] == expected:
        return None
    named = STATE_NAME[expected]
    words = (f"The GSTIN is for {named}. Choose {named}, or correct the GSTIN.")
    return FieldProblem(f"{path}.state", "State", words, row)


PICK_SELLER = "Choose the GSTIN that sells."
SELLER_GONE = ("No address of this form has this GSTIN now. Choose another one, or put "
               "the address back.")


SELLER_NO_ADDRESS = "The place with this GSTIN has no address. Type its address first."
_SELLER = "tax.seller_gstin"


def _tax_problem(doc: Mapping[str, Any]) -> FieldProblem | None:
    """With GST on, the GSTIN that sells is one of this form, and its place has an
    address to print. So nobody removes the premises that sells by mistake."""
    seller = doc["tax"]["seller_gstin"]
    if doc["tax"]["mode"] != CHARGE_GST:
        return None
    sells = [address for address, gstin in (
        (doc["company"]["registered_address"], doc["company"]["gstin"]),
        *((one["address"], one["gstin"]) for one in doc["premises"])) if gstin == seller]
    if seller and any(sells):
        return None
    words = PICK_SELLER if not seller else SELLER_NO_ADDRESS if sells else SELLER_GONE
    return FieldProblem(_SELLER, "GSTIN that sells", words)


def clean_doc(raw: Any) -> dict[str, Any]:
    """The document of a request, cleaned and checked. Raises
    :class:`DetailsShape` for another shape, and :class:`DetailsInvalid` with
    each bad field at once. A premises with no text at all goes away."""
    if not isinstance(raw, Mapping) or set(raw) != {*GROUPS, "premises"}:
        raise DetailsShape("the body does not have the groups of the form")
    problems: list[FieldProblem] = []
    out: dict[str, Any] = {}
    for name, specs in GROUPS.items():
        extra = frozenset({VALIDITY.name}) if name == "defaults" else frozenset()
        out[name] = _group(raw[name], specs, name, problems, extra=extra)
    if not out["defaults"]["currency"]:
        out["defaults"]["currency"] = DEFAULT_CURRENCY

    days = raw["defaults"][VALIDITY.name]
    if days is not None and (isinstance(days, bool) or not isinstance(days, int)):
        raise DetailsShape("defaults.validity_days is not a whole number")
    if days is not None and not 1 <= days <= MAX_VALIDITY_DAYS:
        problems.append(FieldProblem(
            f"defaults.{VALIDITY.name}", VALIDITY.label,
            f"Enter a number of days from 1 to {MAX_VALIDITY_DAYS}."))
    out["defaults"][VALIDITY.name] = days

    rows = raw["premises"]
    if not isinstance(rows, list):
        raise DetailsShape("premises is not a list")
    if len(rows) > MAX_PREMISES:
        raise DetailsInvalid([FieldProblem(
            "premises", "Premises", f"Add at most {MAX_PREMISES} premises.")])
    premises: list[dict[str, Any]] = []
    for i, item in enumerate(rows):
        path, row = f"premises.{i}", i + 1
        before = len(problems)
        one = _group(item, PREMISES_FIELDS, path, problems, row=row)
        if one["gstin"] and len(problems) == before:
            wrong = _state_problem(one, path, row)
            if wrong is not None:
                problems.append(wrong)
        if any(one.values()):
            premises.append(one)
    out["premises"] = premises
    if out["tax"]["mode"] == NO_GST:
        out["tax"]["seller_gstin"] = ""  # nobody sells with GST, so no old pick stays
    # The form draws the pick only with GST on, and :func:`_tax_problem` is its whole rule.
    problems = [p for p in problems if p.field != _SELLER]
    wrong = _tax_problem(out)
    if wrong is not None:
        problems.append(wrong)
    if problems:
        raise DetailsInvalid(problems)
    return out


def _stored_group(raw: Any, specs: tuple[FieldSpec, ...], *, days: bool = False) -> dict[str, Any]:
    """One stored group. A missing field reads as empty, so a later field needs
    no backfill. An unknown field raises: an old process that drops it would
    lose it at the next save."""
    names = {s.name for s in specs}
    if not isinstance(raw, dict) or set(raw) - names - ({VALIDITY.name} if days else set()):
        raise DetailsCorrupt("a stored group has another shape")
    out = {s.name: raw.get(s.name, s.default) for s in specs}
    if not all(isinstance(v, str) for v in out.values()):
        raise DetailsCorrupt("a stored field is not text")
    if any(s.picks and out[s.name] not in s.picks for s in specs):
        raise DetailsCorrupt("a stored field is not one of its words")
    return out


def _parse(row: Any) -> Details:
    """The details of a stored row. No row is the empty document. A value of
    another shape raises :class:`DetailsCorrupt`, never an empty form."""
    if row is None:
        return Details()
    raw = row.value
    if isinstance(raw, str | bytes):
        try:
            raw = json.loads(raw)
        except ValueError:
            raise DetailsCorrupt("the stored value is not JSON") from None
    if not isinstance(raw, dict) or set(raw) - {*GROUPS, "premises"}:
        raise DetailsCorrupt("the stored value has another shape")
    doc: dict[str, Any] = {
        name: _stored_group(raw.get(name, {}), specs, days=name == "defaults")
        for name, specs in GROUPS.items()}
    days = (raw.get("defaults") or {}).get(VALIDITY.name)
    if days is not None and (isinstance(days, bool) or not isinstance(days, int)):
        raise DetailsCorrupt("the stored validity is not a number")
    doc["defaults"][VALIDITY.name] = days
    rows = raw.get("premises", [])
    if not isinstance(rows, list):
        raise DetailsCorrupt("the stored premises are not a list")
    doc["premises"] = [_stored_group(r, PREMISES_FIELDS) for r in rows]
    stamp = getattr(row, "updated_at", None)
    return Details(doc=doc, updated_by=getattr(row, "updated_by", None) or None,
                   updated_at=stamp.isoformat() if hasattr(stamp, "isoformat") else stamp)


def changed_fields(old: Mapping[str, Any], new: Mapping[str, Any]) -> tuple[str, ...]:
    """The path of each field that differs, such as ``payment.ifsc`` or
    ``premises.2.gstin``. The row number is the one that a person reads. It
    holds names only, so the audit line may hold it."""
    out: list[str] = []
    for name in GROUPS:
        out += [f"{name}.{key}" for key in new[name] if old[name].get(key) != new[name][key]]
    before, after = old["premises"], new["premises"]
    blank = {s.name: "" for s in PREMISES_FIELDS}
    for i in range(max(len(before), len(after))):
        a = before[i] if i < len(before) else blank
        b = after[i] if i < len(after) else blank
        out += [f"premises.{i + 1}.{key}" for key in blank if a[key] != b[key]]
    return tuple(out)


# ── The store ───────────────────────────────────────────────────────────────


async def read_details(db: Any) -> Details:
    """The details of the bound org. Raises on a fault of the database and on a
    stored value of another shape. It never answers a default for a fault."""
    return _parse((await db.execute(text(_READ_SQL), {"key": SETTING_KEY})).first())


def _stored(doc: Mapping[str, Any]) -> str:
    """The JSON of the row. It leaves each group of :data:`_LATER` out while it holds
    the usual values, so an older process can read the row after a rollback. The layout
    and the pictures came after the columns (OI-6b-2, OI-6b-5b), so the usual ones are not
    in the group either."""
    usual = empty_doc()
    kept = {k: v for k, v in doc.items() if k not in _LATER or v != usual[k]}
    if "format" in kept:
        late = {k for k in ("layout", "picture") if kept["format"][k] == usual["format"][k]}
        kept["format"] = {k: v for k, v in kept["format"].items() if k not in late}
    return json.dumps(kept)


def _same_time(stored: str | None, expected: datetime) -> bool:
    """True when *stored* is the instant *expected*. It compares instants."""
    if stored is None:
        return False
    try:
        return datetime.fromisoformat(stored) == expected
    except ValueError:
        return False


async def save_details(db: Any, *, doc: dict[str, Any], by: str,
                       if_match: datetime | None) -> Saved:
    """Write *doc*, which :func:`clean_doc` gave. *if_match* is the stored time
    that the admin read, or None when that read found no saved details. When the
    row does not agree, :class:`DetailsStale` raises and nothing is written. A
    document that is equal to the stored one is not written. ⚠️ One caller:
    ``routes/document_details.py``."""
    params = {"key": SETTING_KEY, "value": _stored(doc), "by": by}
    if if_match is None:
        row = (await db.execute(text(_INSERT_SQL), params)).first()
        if row is None:  # a row exists, and this admin never saw it
            raise DetailsStale(await read_details(db))
        return Saved(_saved(doc, row), changed_fields(empty_doc(), doc), True)
    old = _parse((await db.execute(text(_LOCK_SQL), {"key": SETTING_KEY})).first())
    if not _same_time(old.updated_at, if_match):
        raise DetailsStale(old)
    fields = changed_fields(old.doc, doc)
    if not fields:
        return Saved(old, (), False)
    row = (await db.execute(text(_UPDATE_SQL), params)).first()
    if row is None:  # the locked row is gone: never answer a write that did not land
        raise DetailsCorrupt("the row of the details is not writable")
    return Saved(_saved(doc, row), fields, True)


def _saved(doc: dict[str, Any], row: Any) -> Details:
    return Details(doc=doc, updated_by=row.updated_by or None,
                   updated_at=row.updated_at.isoformat())


async def printable_details(db: Any) -> dict[str, Any]:
    """The details that a document prints, for a PDF and for the tax of a quote. It adds
    ``state_name`` to each premises, and it leaves out who saved them. It raises
    on a fault, so a document never prints with an empty bank by mistake. It raises too
    when the GSTIN that sells has no place, so a document never names another seller.

    ⚠️ In-process only. Never return this answer from an HTTP route: a member
    may make a quote, and only an admin reads the bank details on their own."""
    doc = (await read_details(db)).doc
    if _tax_problem(doc) is not None:
        raise SellerGone("the GSTIN that sells has no place in the stored details")
    premises = [{**one, "state_name": STATE_NAME.get(one["state"], "")}
                for one in doc["premises"]]
    return {**doc, "premises": premises}


async def usual_validity_days(db: Any) -> int | None:
    """How many days a quote of the bound org stays valid, for the first
    ``valid_until`` of a new quote (CRX 10g-2). None when the admin set none.

    It gives the number alone, so a member who makes a quote learns no other
    detail. It never raises: a fault of the read or of the stored value gives None,
    and the savepoint keeps the transaction of the quote usable. The log names the
    class of the fault only."""
    try:
        async with db.begin_nested():
            days = (await read_details(db)).doc["defaults"][VALIDITY.name]
    except Exception as exc:
        _log.warning("document_details.validity_unread", error=type(exc).__name__)
        return None
    return days if days is not None and 1 <= days <= MAX_VALIDITY_DAYS else None


# ── The flag, and the choices of the form ───────────────────────────────────


def details_allowed(organization_id: str | None) -> bool:
    """True when ``ORG_DOCUMENT_DETAILS_ORGS`` holds the org, or holds ``*``.

    The one reader of the flag. The org comes from the session, never from
    request input (R5). It reads ``get_settings()`` on each call, so a flag
    reload applies a change. A fault reads as off. Default empty, so OFF.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "org_document_details_orgs", "") or "")
    except Exception:
        return False
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


def form_choices() -> dict[str, Any]:
    """The lists that the form offers, so the web app holds no second copy. Each
    state carries the first two digits of its GSTINs."""
    digits: dict[str, list[str]] = {}
    for number, code in GSTIN_STATES.items():
        digits.setdefault(code, []).append(number)
    return {
        "states": [{"code": code, "name": name, "gstin": digits.get(code, [])}
                   for code, name in STATE_NAME.items()],
        "currencies": list(PRICE_CURRENCIES),
        "max_premises": MAX_PREMISES,
    }
