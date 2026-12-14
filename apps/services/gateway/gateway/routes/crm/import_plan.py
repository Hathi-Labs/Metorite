"""CRM · the plan of an import: what each row of a file would make (CRX-2, 6a).

Spec: ``project-docs/specs/crm_complete.md`` §12 6a. This is the pure half. It
opens no connection, calls no model and writes nothing. ``imports.py`` reads the
rows and the records, and it writes.

* :func:`first_map` matches each column to a field: by its name
  (``gateway.table_file.match_headers``), then by what its values look like.
* :func:`questions` finds a date or a number that reads two ways (R2). With no
  answer, the import does not start.
* :func:`plan_row` gives the values of one row, or the reasons it is left out.
* :class:`Index` finds the record or the earlier row that a row repeats (R3).

A cell is outside data. The words of a problem quote a cell, cut short, and only
the admin who holds the file reads them.

Fence: ``tests/unit/test_crm_import_plan.py``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from gateway.routes.crm.core import SYSTEM_FIELDS, compute_lead_name
from gateway.routes.crm.field_studio import CustomField, check_plain, option_choices
from gateway.routes.crm.form_lead import phone_key
from gateway.table_file import ERRORS, Cell, match_headers, norm

#: The record types that a file can make.
IMPORTABLE: tuple[str, ...] = ("leads", "contacts", "organizations")
#: The one column that holds a first and a last name. No record has it.
FULL_NAME = "full_name"
CUSTOM = "custom."
#: A phone with fewer digits is no key of a person.
PHONE_KEY_MIN = 6
DATE_ORDERS = ("dmy", "mdy")
NUMBER_STYLES = ("point", "comma")

_NUMBERS = frozenset({"number", "decimal", "percent", "currency"})
_DATES = frozenset({"date", "datetime"})
#: Web addresses that many companies share, so they name no company.
_SHARED_SITES = frozenset({
    "facebook.com", "instagram.com", "linkedin.com", "google.com", "youtube.com",
    "twitter.com", "x.com", "wa.me", "linktr.ee", "indiamart.com", "justdial.com",
    "sites.google.com", "business.site",
})

#: More names of a field, as files call it. The label of the field is a name too.
_PERSON: dict[str, tuple[str, ...]] = {
    "first_name": ("given name", "forename"),
    "last_name": ("surname", "family name"),
    "email": ("email address", "e-mail", "mail id", "email id", "mail", "work email",
              "primary email"),
    "phone": ("phone number", "telephone", "tel", "contact number", "contact no", "phone no",
              "work phone", "landline"),
    "mobile": ("mobile number", "mobile no", "cell", "cell phone", "mobile phone", "whatsapp",
               "whatsapp number"),
    "owner_email": ("owner", "owner name", "assigned to", "sales rep", "salesperson",
                    "lead owner", "contact owner", "account manager"),
    "description": ("notes", "note", "comments", "comment", "remarks", "message"),
    "linkedin_url": ("linkedin profile",),
}
_FIRM: dict[str, tuple[str, ...]] = {
    "website": ("web site", "url", "domain", "company website", "web", "web address"),
    "industry": ("sector",),
    "no_of_employees": ("employees", "employee count", "number of employees", "company size"),
    "annual_revenue": ("revenue", "turnover"),
}
_NAMES: dict[str, dict[str, tuple[str, ...]]] = {
    "leads": {
        **_PERSON, **_FIRM,
        FULL_NAME: ("name", "contact name", "contact person", "person", "customer name"),
        "organization_name": ("company name", "organization", "organisation", "account",
                              "account name", "business name", "firm"),
        "lead_source": ("source", "channel"),
        "status_id": ("status", "lead status", "stage"),
        "lost_reason_id": ("reason lost", "loss reason"),
    },
    "contacts": {
        **_PERSON,
        FULL_NAME: ("name", "contact name", "contact", "person"),
        "title": ("job title", "designation", "position", "role"),
        "company_id": ("company name", "organization", "organisation", "account",
                       "account name"),
    },
    "organizations": {
        **_PERSON, **_FIRM,
        "name": ("company", "organization", "organisation", "account", "account name",
                 "organization name", "business name", "firm"),
    },
}


class CellProblem(ValueError):
    """Why a cell gives no value, in words for a person."""


@dataclass(frozen=True)
class ImportField:
    """One field that a column can fill."""

    key: str
    label: str
    type: str
    required: bool = False
    options: tuple[Any, ...] = ()
    default: Any = None

    @property
    def check(self) -> CustomField:
        return CustomField(key=self.key, label=self.label, type=self.type,
                           options=self.options, required=False, default_value=None,
                           lookup_target=None, retired=False)


@dataclass(frozen=True)
class Stage:
    id: str
    name: str
    type: str


@dataclass(frozen=True)
class Context:
    """What a row is read against. The database gave each part of it."""

    entity: str
    fields: Mapping[str, ImportField]
    #: The field of each column, or None for a column that is left out.
    mapping: Sequence[str | None]
    headers: Sequence[str]
    date_order: str | None = None
    number_style: str | None = None
    zone: str = "UTC"
    #: Each active member: the lower-case email, and the lower-case name.
    emails: frozenset[str] = frozenset()
    names: Mapping[str, str | None] = field(default_factory=dict)
    #: By lower-case name.
    stages: Mapping[str, Stage] = field(default_factory=dict)
    reasons: Mapping[str, str] = field(default_factory=dict)


@dataclass
class Row:
    """What one row of the file says."""

    n: int
    #: The columns of the record.
    values: dict[str, Any] = field(default_factory=dict)
    custom: dict[str, Any] = field(default_factory=dict)
    #: The company of a contact, by name.
    company: str | None = None
    #: Why the row is left out.
    problems: list[str] = field(default_factory=list)
    #: Why it is left out when it would make a NEW record.
    missing: list[str] = field(default_factory=list)
    #: What the report says about a row that does come in.
    notes: list[str] = field(default_factory=list)

    @property
    def email(self) -> str:
        return str(self.values.get("email") or "").lower()

    @property
    def phones(self) -> tuple[str, ...]:
        keys = (phone_key(self.values.get(k)) for k in ("phone", "mobile"))
        return tuple(dict.fromkeys(k for k in keys if len(k) >= PHONE_KEY_MIN))


# ── The fields and the map ──────────────────────────────────────────────────


def import_fields(entity: str, layout: Iterable[Any]) -> dict[str, ImportField]:
    """The fields that a column of *entity* can fill, in the order of the layout.
    *layout* is ``fields.read_layout(...).fields``, with the names of the admin."""
    system = {f.key for f in SYSTEM_FIELDS[entity]}
    out: dict[str, ImportField] = {}
    if entity != "organizations":
        out[FULL_NAME] = ImportField(FULL_NAME, "Full name", "text")
    for f in layout:
        if f.is_system:
            if f.key in system:
                kind = "text" if f.key in ("company_id", "status_id", "lost_reason_id",
                                           "owner_email") else f.type
                out[f.key] = ImportField(f.key, f.label, kind)
        elif not f.retired and f.type != "lookup":
            key = CUSTOM + f.key
            out[key] = ImportField(key, f.label, f.type, bool(f.required),
                                   tuple(f.options or ()), f.default_value)
    return out


_EMAIL_LIKE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_SITE_LIKE = re.compile(r"(https?://|www\.)\S+", re.IGNORECASE)


def first_map(entity: str, fields: Mapping[str, ImportField], headers: Sequence[str],
              rows: Sequence[Sequence[Cell]]) -> list[tuple[str | None, str | None]]:
    """``(field, how)`` of each column. ``how`` is ``name`` or ``values``."""
    names = {k: (f.label, *_NAMES[entity].get(k, ())) for k, f in fields.items()}
    by_name = match_headers(headers, names)
    out: list[tuple[str | None, str | None]] = [
        (by_name[h], "name") if h in by_name else (None, None) for h in headers]
    for key, like in (("email", _EMAIL_LIKE), ("website", _SITE_LIKE)):
        if key not in fields or any(k == key for k, _ in out):
            continue
        for i, (taken, _) in enumerate(out):
            cells = [str(r[i]) for r in rows[:200] if i < len(r) and r[i] != ""]
            if taken is None and len(cells) >= 2 and (
                    sum(bool(like.fullmatch(c)) for c in cells) >= 0.8 * len(cells)):
                out[i] = (key, "values")
                break
    return out


def clean_map(fields: Mapping[str, ImportField], headers: Sequence[str],
              given: Sequence[Any]) -> list[str | None]:
    """The map that an admin sent, checked. ``ValueError`` in plain words."""
    if len(given) != len(headers):
        raise ValueError("The list of columns does not match the file. Load the page again.")
    used: set[str] = set()
    out: list[str | None] = []
    for key in given:
        if key in (None, ""):
            out.append(None)
            continue
        if not isinstance(key, str) or key not in fields:
            raise ValueError("A column points to a field that is gone. Load the page again.")
        if key in used:
            raise ValueError(f"Two columns go to {fields[key].label}. Pick one of them.")
        used.add(key)
        out.append(key)
    return out


# ── Dates and numbers that read two ways ────────────────────────────────────

_TIME = r"(?:[ T,]+(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*([ap]\.?m\.?)?)?"
_ISO = re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})" + _TIME + r"(Z|[+-]\d{2}:\d{2})?", re.I)
_TWO_WAYS = re.compile(r"(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4}|\d{2})" + _TIME, re.I)
_DAY_WORD = re.compile(r"(\d{1,2})(?:st|nd|rd|th)?[-/. ]+([a-z]{3,9})\.?,?[-/. ]+(\d{4}|\d{2})"
                       + _TIME, re.I)
_WORD_DAY = re.compile(r"([a-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})" + _TIME, re.I)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def date_order_of(text: str) -> str | None:
    """``dmy`` or ``mdy`` when the text proves it, ``?`` when it reads two
    ways, and None for a date that has one reading or for no date."""
    m = _TWO_WAYS.fullmatch(text.strip())
    if m is None:
        return None
    a, b = int(m[1]), int(m[2])
    if a > 12 >= b:
        return "dmy"
    if b > 12 >= a:
        return "mdy"
    return "?" if a != b else None


def _year(text: str) -> int:
    y = int(text)
    return y if len(text) == 4 else (2000 + y if y < 70 else 1900 + y)


def _month(word: str) -> int:
    return _MONTHS.index(word[:3].lower()) + 1


def parse_date(text: str, order: str | None) -> datetime:
    """The date of *text*, or ValueError. Read it by ``date()`` when the field
    takes no time."""
    text = text.strip()
    zone: str | None = None
    if m := _ISO.fullmatch(text):
        y, mo, d, clock, zone = int(m[1]), int(m[2]), int(m[3]), m.groups()[3:7], m[8]
    elif m := _TWO_WAYS.fullmatch(text):
        a, b = int(m[1]), int(m[2])
        if order is None:
            order = date_order_of(text)
            if order == "?":
                raise ValueError(text)
        (d, mo) = (b, a) if order == "mdy" else (a, b)
        y, clock = _year(m[3]), m.groups()[3:7]
    elif m := _DAY_WORD.fullmatch(text):
        d, mo, y, clock = int(m[1]), _month(m[2]), _year(m[3]), m.groups()[3:7]
    elif m := _WORD_DAY.fullmatch(text):
        mo, d, y, clock = _month(m[1]), int(m[2]), int(m[3]), m.groups()[3:7]
    else:
        raise ValueError(text)
    hour, minute, second = (int(x or 0) for x in clock[:3])
    half = (clock[3] or "").lower().replace(".", "")
    if half and not 1 <= hour <= 12:
        raise ValueError(text)
    if half == "pm" and hour < 12:
        hour += 12
    elif half == "am" and hour == 12:
        hour = 0
    found = datetime(y, mo, d, hour, minute, second)
    if not 1900 <= y <= 2200:
        raise ValueError(text)
    if zone:
        found = found.replace(tzinfo=datetime.fromisoformat(
            "2000-01-01T00:00" + zone.upper().replace("Z", "+00:00")).tzinfo)
    return found


_CURRENCY = re.compile(r"(?:^|(?<=-))(?:₹|\$|€|£|rs\.?|inr|usd|eur|gbp|aed)\s*|\s*(?:₹|€|inr|usd|eur"
                    r"|gbp|aed|%)$", re.I)


def _bare(text: str) -> str:
    text = re.sub(r"[\s']", "", text)
    return _CURRENCY.sub("", _CURRENCY.sub("", text))


_MARK = re.compile(r"₹|\$|€|£|\b(?:rs|inr|usd|eur|gbp|aed)\b", re.I)
_ONE_MARK = {"rs": "₹", "inr": "₹", "usd": "$", "eur": "€", "gbp": "£"}


def money_marks(ctx: Context, rows: Iterable[Sequence[Cell]]) -> list[str]:
    """The currencies that the number columns of the file name. A record keeps
    the number only, so the plan says it."""
    columns = [i for i, k in enumerate(ctx.mapping)
               if k is not None and ctx.fields[k].type in _NUMBERS]
    seen: set[str] = set()
    for row in rows:
        for i in columns:
            if i < len(row) and isinstance(row[i], str):
                seen |= {_ONE_MARK.get(m.lower(), m.upper()) for m in _MARK.findall(row[i])}
    return sorted(seen)


def number_style_of(text: str) -> str | None:
    """``point`` (1,234.5) or ``comma`` (1.234,5) when the text proves it, ``?``
    when it reads two ways, and None for a plain number or for no number."""
    t = _bare(text).lstrip("-+")
    if not re.fullmatch(r"\d[\d.,]*", t):
        return None
    dots, commas = t.count("."), t.count(",")
    if dots and commas:
        return "point" if t.rindex(".") > t.rindex(",") else "comma"
    if not dots and not commas:
        return None
    mark, count = (".", dots) if dots else (",", commas)
    if count > 1:
        return "comma" if mark == "." else "point"
    head, tail = t.split(mark)
    if len(tail) == 3 and 1 <= len(head) <= 3 and head.strip("0"):
        return "?"
    return "point" if mark == "." else "comma"


_POINT = re.compile(r"-?(?:\d+|\d{1,3}(?:,\d{2,3})*,\d{3})(?:\.\d+)?")
_COMMA = re.compile(r"-?(?:\d+|\d{1,3}(?:\.\d{3})+)(?:,\d+)?")


def parse_number(text: str, style: str | None) -> int | float:
    """The number of *text*, or ValueError."""
    t = _bare(text).lstrip("+")
    style = style or number_style_of(text) or "point"
    if style == "point" and _POINT.fullmatch(t):
        t = t.replace(",", "")
    elif style == "comma" and _COMMA.fullmatch(t):
        t = t.replace(".", "").replace(",", ".")
    else:
        raise ValueError(text)
    try:
        value = Decimal(t)
    except InvalidOperation:
        raise ValueError(text) from None
    return int(value) if value == value.to_integral_value() else float(value)


@dataclass(frozen=True)
class Question:
    """One thing that the file says two ways."""

    #: ``dates`` or ``numbers``.
    kind: str
    examples: tuple[str, ...]
    #: ``dmy``, ``mdy``, ``point``, ``comma``, or None for no answer yet.
    answer: str | None
    #: ``file`` when a value of the file decided it, ``you`` when the admin did.
    by: str | None


def questions(ctx: Context, rows: Iterable[Sequence[Cell]]) -> list[Question]:
    """The dates and the numbers of the mapped columns that read two ways."""
    out: list[Question] = []
    rows = list(rows)
    for kind, types, read, given in (
        ("dates", _DATES, date_order_of, ctx.date_order),
        ("numbers", _NUMBERS, number_style_of, ctx.number_style),
    ):
        columns = [i for i, k in enumerate(ctx.mapping)
                   if k is not None and ctx.fields[k].type in types]
        seen: set[str] = set()
        examples: dict[str, None] = {}
        for row in rows:
            for i in columns:
                cell = row[i] if i < len(row) else ""
                found = read(cell) if isinstance(cell, str) and cell else None
                if found == "?":
                    if len(examples) < 3:
                        examples[str(cell)[:40]] = None
                elif found:
                    seen.add(found)
        if not examples:
            continue
        told = next(iter(seen)) if len(seen) == 1 else None
        out.append(Question(kind=kind, examples=tuple(examples), answer=given or told,
                            by="you" if given else "file" if told else None))
    return out


def with_answers(ctx: Context, found: Iterable[Question]) -> Context:
    """*ctx* with the answers that the file gave."""
    from dataclasses import replace

    for q in found:
        ctx = replace(ctx, **{"date_order" if q.kind == "dates" else "number_style": q.answer})
    return ctx


# ── One cell ────────────────────────────────────────────────────────────────


def cell_text(cell: Cell) -> str:
    """A cell as text. The quote that a spreadsheet adds before a ``=`` or a
    ``+``, as our own download does (``csv_export.csv_cell``), goes."""
    if isinstance(cell, bool):
        return "Yes" if cell else "No"
    if isinstance(cell, float):
        return f"{cell:.15g}"
    text = str(cell).strip()
    if text[:1] == "'" and text[1:2] in ("=", "+", "-", "@"):
        text = text[1:]
    return text


def short(cell: Cell, limit: int = 60) -> str:
    text = " ".join(cell_text(cell).split())
    return f'"{text if len(text) <= limit else text[:limit - 1] + "…"}"'


_WHY = {
    "email": "is not an email address", "phone": "is not a phone number",
    "url": "is not a web address", "date": "is not a date", "datetime": "is not a date",
    "number": "is not a whole number", "decimal": "is not a number",
    "percent": "is not a number", "currency": "is not a number",
    "boolean": "is not yes or no", "select": "is not one of its choices",
    "multiselect": "is not one of its choices", "text": "is too long",
    "textarea": "is too long",
}
_YES = frozenset({"yes", "y", "true", "1"})
_NO = frozenset({"no", "n", "false", "0"})


def _choice(options: Sequence[Any], text: str) -> str:
    for word, value in option_choices(list(options)).items():
        if value is not None and norm(word) == norm(text) and norm(text):
            return value
    raise ValueError(text)


def coerce(f: ImportField, cell: Cell, ctx: Context) -> Any:
    """The value of a cell that is not empty, as the record stores it."""
    text = cell_text(cell)
    if text in ERRORS:
        raise CellProblem(
            f"{f.label}: a formula in the file has no result. Open the file in Excel, save it, "
            "and pick it again." if text == "#NO RESULT"
            else f"{f.label}: a formula in the file failed ({text}).")
    try:
        value: Any = text
        if f.type in _NUMBERS:
            value = cell if isinstance(cell, int | float) and not isinstance(cell, bool) \
                else parse_number(text, ctx.number_style)
        elif f.type in _DATES:
            if not isinstance(cell, str):
                raise ValueError(text)
            found = parse_date(text, ctx.date_order)
            if f.type == "date":
                value = found.date().isoformat()
            else:
                value = (found if found.tzinfo else
                         found.replace(tzinfo=ZoneInfo(ctx.zone))).isoformat()
        elif f.type == "boolean":
            if text.lower() not in _YES | _NO:
                raise ValueError(text)
            value = text.lower() in _YES
        elif f.type == "email":
            value = text.lower()
        elif f.type == "url" and not re.match(r"https?://", text, re.I):
            if "." not in text:
                raise ValueError(text)
            value = "https://" + text
        elif f.type == "select":
            value = _choice(f.options, text)
        elif f.type == "multiselect":
            parts = [p.strip() for p in re.split(r"[;,|]", text) if p.strip()]
            try:
                value = [_choice(f.options, text)]
            except ValueError:
                value = [_choice(f.options, p) for p in parts]
        return check_plain(f.check, value)
    except (ValueError, OverflowError, HTTPException):
        raise CellProblem(f"{f.label}: {short(cell)} {_WHY.get(f.type, 'is not a value')}.") from None


# ── One row ─────────────────────────────────────────────────────────────────


def _owner(text: str, ctx: Context) -> str | None:
    email = text.lower()
    if email in ctx.emails:
        return email
    return ctx.names.get(email)


def _split_name(text: str) -> tuple[str, str | None]:
    first, _, last = " ".join(text.split()).partition(" ")
    return first, last or None


def plan_row(n: int, cells: Sequence[Cell], ctx: Context) -> Row:
    """What the row *n* of the file says."""
    row = Row(n)
    if any(c != "" for c in cells[len(ctx.headers):]):
        row.problems.append("The row has more cells than the heading row. Look for a comma "
                            "that has no quotes around it.")
        return row
    stage_word = reason_word = ""
    for i, key in enumerate(ctx.mapping):
        cell = cells[i] if i < len(cells) else ""
        if key is None or cell == "" or (isinstance(cell, str) and not cell.strip()):
            continue
        f = ctx.fields[key]
        try:
            value = coerce(f, cell, ctx)
        except CellProblem as exc:
            row.problems.append(str(exc))
            continue
        if key == FULL_NAME:
            first, last = _split_name(value)
            row.values.setdefault("first_name", first)
            if last:
                row.values.setdefault("last_name", last)
        elif key == "company_id":
            row.company = value
        elif key == "status_id":
            stage_word = value
        elif key == "lost_reason_id":
            reason_word = value
        elif key == "owner_email":
            who = _owner(value, ctx)
            if who:
                row.values["owner_email"] = who
            else:
                row.notes.append(f"{f.label}: {short(value)} is not a member of your company, "
                                 "so you are the owner.")
        elif key.startswith(CUSTOM):
            row.custom[key.removeprefix(CUSTOM)] = value
        else:
            row.values[key] = value
    _stage(row, ctx, stage_word, reason_word)
    _required(row, ctx)
    return row


def _stage(row: Row, ctx: Context, stage_word: str, reason_word: str) -> None:
    reason = ctx.reasons.get(reason_word.lower()) if reason_word else None
    if reason:
        row.values["lost_reason_id"] = reason
    elif reason_word:
        row.notes.append(f"Your CRM has no lost reason {short(reason_word)}, so it is left out.")
    if not stage_word:
        return
    stage = ctx.stages.get(stage_word.lower())
    if stage is None:
        row.notes.append(f"Your CRM has no status {short(stage_word)}, so the record starts in "
                         "the first one.")
    elif stage.type == "lost" and not reason:
        row.missing.append(f"The status {short(stage.name)} needs a lost reason.")
    else:
        row.values["status_id"] = stage.id


def _required(row: Row, ctx: Context) -> None:
    v = row.values
    if ctx.entity == "organizations":
        if not v.get("name"):
            row.missing.append("The row has no company name.")
    elif ctx.entity == "contacts":
        if not any(v.get(k) for k in ("first_name", "last_name", "email", "phone", "mobile")):
            row.missing.append("The row has no name, email or phone.")
    elif not any(v.get(k) for k in ("first_name", "last_name", "lead_name", "email", "phone",
                                    "mobile", "organization_name")):
        row.missing.append("The row has no name, company, email or phone.")
    for key, f in ctx.fields.items():
        if not key.startswith(CUSTOM):
            continue
        name = key.removeprefix(CUSTOM)
        if f.required and f.default is None and name not in row.custom:
            row.missing.append(f"{f.label} is empty, and each new record needs it.")


def display_name(entity: str, row: Row) -> str:
    """The name of a row, as a list shows it."""
    v = row.values
    if entity == "organizations":
        return str(v.get("name") or "")
    if entity == "contacts":
        person = " ".join(str(v[k]) for k in ("first_name", "last_name") if v.get(k))
        return person or str(v.get("email") or v.get("phone") or v.get("mobile") or "")
    if not any(v.get(k) for k in ("first_name", "last_name", "lead_name", "organization_name",
                                  "email")):
        return str(v.get("phone") or v.get("mobile") or "")
    return compute_lead_name(v)


# ── Duplicates ──────────────────────────────────────────────────────────────


def fold(text: Any) -> str:
    return " ".join(str(text or "").split()).lower()


def site(text: Any) -> str:
    """The web domain of a company, or ``""``."""
    t = re.sub(r"^(https?://)?(www\.)?", "", str(text or "").strip().lower())
    t = re.split(r"[/?#:]", t)[0]
    return "" if t in _SHARED_SITES or "." not in t else t


@dataclass(frozen=True)
class Known:
    """A record that a row can repeat, or an earlier row of the file."""

    kind: str
    id: str
    name: str
    email: str = ""
    phones: tuple[str, ...] = ()
    company: str = ""
    site: str = ""
    #: The first and last name of a lead. Its ``name`` can hold other words.
    person: str = ""
    #: The row of the file that made it, or None for a record of the CRM.
    row: int | None = None


class Index:
    """The records that a row can repeat. The first one added wins each key."""

    def __init__(self, entity: str) -> None:
        self.entity = entity
        self._by: dict[tuple[str, str], Known] = {}
        #: A phone can be the phone of an office, so it keeps each one.
        self._phones: dict[str, list[Known]] = {}

    def _keys(self, k: Known) -> list[tuple[str, str]]:
        keys: list[tuple[str, str]] = []
        if self.entity == "organizations":
            if k.site:
                keys.append(("site", k.site))
            keys.append(("name", fold(k.name)))
            return keys
        if k.email:
            keys.append(("email", k.email))
        # A contact of the CRM is no lead with that name: only a lead is.
        if fold(k.name) and not (self.entity == "leads" and k.kind == "contacts"):
            keys.append(("name", f"{fold(k.name)}\n{fold(k.company)}"))
        return keys

    def add(self, known: Known) -> None:
        for key in self._keys(known):
            self._by.setdefault(key, known)
        for phone in known.phones if self.entity != "organizations" else ():
            self._phones.setdefault(phone, []).append(known)

    def find(self, row: Row) -> tuple[Known, str] | None:
        """The record that *row* repeats, and the key that says so."""
        return self.find_known(known_of(self.entity, row, ""))

    def find_known(self, probe: Known) -> tuple[Known, str] | None:
        """The same for an entry that is read already (the duplicates of 6b)."""
        keys = self._keys(probe)
        if self.entity != "organizations" and (probe.email or probe.phones):
            keys = [k for k in keys if k[0] != "name"]
        for key in keys:
            hit = self._by.get(key)
            if hit is not None:
                return hit, key[0]
        for phone in probe.phones:
            for hit in self._phones.get(phone, ()):
                if same_person(probe, hit):
                    return hit, "phone"
        return None


def same_person(a: Known, b: Known) -> bool:
    """Whether two entries with one phone are one person. Many people share the
    phone of an office, so the phone alone says nothing. Two emails that differ
    are two people. With an email on one side only, or on none, the names decide."""
    if a.email and b.email:
        return a.email == b.email
    names = {fold(a.name), fold(a.person)} - {""}
    return bool(names & {fold(b.name), fold(b.person)})


def known_of(entity: str, row: Row, ident: str) -> Known:
    v = row.values
    company = row.company if entity == "contacts" else v.get("organization_name")
    return Known(kind=entity, id=ident, name=display_name(entity, row), email=row.email,
                 phones=row.phones, company=fold(company), site=site(v.get("website")),
                 row=row.n)


#: Why two are the same, in words.
SAME = {"email": "Same email", "phone": "Same phone", "site": "Same web address",
        "name": "Same name"}
_NOUN = {"leads": "lead", "contacts": "person", "organizations": "company"}


def match_words(hit: Known, how: str) -> str:
    """Why a row is a duplicate: 'Same email as the lead Asha Rao'."""
    if hit.row is not None:
        return f"{SAME[how]} as row {hit.row} of this file"
    return f"{SAME[how]} as the {_NOUN[hit.kind]} {short(hit.name)[1:-1]}"


__all__ = [
    "CUSTOM", "DATE_ORDERS", "FULL_NAME", "IMPORTABLE", "NUMBER_STYLES", "SAME", "CellProblem",
    "Context", "ImportField", "Index", "Known", "Question", "Row", "Stage", "cell_text",
    "clean_map", "coerce", "date_order_of", "display_name", "first_map", "fold",
    "import_fields", "known_of", "match_words", "money_marks",
    "number_style_of", "parse_date", "parse_number", "plan_row", "questions", "same_person", "short", "site",
    "with_answers",
]
