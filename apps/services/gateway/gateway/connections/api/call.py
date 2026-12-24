"""The pure steps of one API call (API-3, D228).

Spec: ``project-docs/specs/api_connections.md`` §2.3 and §2.3a. The routes
are in ``gateway/routes/api_connections.py``. They do the I/O, and they call
these helpers in the order of §2.3.

* :func:`check_host` is step 7: the API host of the row must be a host of the
  template, and of the client's own list when the template names a client.
  A template with a host suffix takes a customer host that passes
  ``template.suffix_host`` (API-11).
* :func:`secret_forms` and :func:`scrub` are step 9: each literal credential
  value goes, also in its URL-encoded, JSON-escaped and scheme forms.
* :func:`clean` is step 8 and step 9 on a parsed answer: hidden characters
  go, each secret field goes, and each text passes :func:`scrub`. The caller
  passes the strip of hidden characters (``acb_skills.hidden_text
  .strip_hidden``), because this package imports no ``acb_skills``.
* :func:`plain_number` is the strict number rule of the gateway total
  (§2.3a, decision d). :class:`Adder` adds the pages.
* :func:`daily_budget` is the budget of §2.3a, decision c.
* :func:`limit_kind` says which limit of the API a 429 names (task 6024).
* :func:`project` keeps the fields of a projection of each row, and
  :func:`table` gives the projected rows as columns and rows, the form that
  the chat gets and that the size check measures (API-10c-P).
* :class:`Summarizer` adds one number field of the rows of a walk for each
  group and each age bucket (API-10c-P). :func:`age_bucket` is the ONE rule
  of a bucket.

This module does no I/O. It reads no setting, no environment and no
credential store, and it imports no ``acb_skills`` (the purity fence of
``tests/unit/test_api_templates.py``). Fences:
``tests/unit/test_api_call_egress.py``, ``tests/unit/test_api_call_limits.py``
and ``tests/unit/test_api_no_env_credentials.py``.
"""

from __future__ import annotations

import functools
import json
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import (
    Context,
    Decimal,
    DivisionByZero,
    Inexact,
    InvalidOperation,
    Overflow,
    Underflow,
)
from typing import Any
from urllib.parse import quote_plus

from gateway.connections.api.template import (
    GroupBy,
    Projection,
    Summary,
    Template,
    Total,
    suffix_host,
)
from gateway.crm_sources.base import UntrustedHost

#: The text that takes the place of a credential value.
REMOVED = "[removed]"

#: The daily budget of a connection whose template names no daily cap
#: (§2.3a, decision c): half of a careful guess of 1000 calls a day.
DEFAULT_DAILY_BUDGET = 500

#: The shortest credential value that the remover takes. The gateway refuses
#: a row with a shorter one, so a value of one letter never turns each such
#: letter of an answer into :data:`REMOVED` (§2.3a).
MIN_SECRET = 8

#: The length of the start and of the end of a credential that the remover
#: also removes, so a partial echo of a credential goes too.
SECRET_PART = 16

#: The largest exponent of a number that the total adds, either way. A
#: larger one counts as ``not_numbers`` (§2.3a, decision d).
MAX_EXPONENT = 40

#: The longest figure of a total. A longer one is refused as ``not_exact``.
MAX_FIGURE = 100

#: The arithmetic of the total. Each fault raises, so a sum never rounds or
#: overflows in silence.
SUM_CONTEXT = Context(prec=80, Emax=200, Emin=-200,
                      traps=[Inexact, Overflow, Underflow, InvalidOperation, DivisionByZero])

#: The deepest nesting of an answer that :func:`clean` walks. A deeper answer
#: is refused, so a hostile answer cannot exhaust the stack.
MAX_DEPTH = 32

#: The longest error message of the API that a refusal passes on.
MAX_MESSAGE = 200

#: The two limits that a 429 of an API can name (task 6024). ``busy`` ends in
#: minutes, and ``daily_limit`` ends tomorrow.
LIMIT_BUSY = "busy"
LIMIT_DAILY = "daily_limit"

#: The CLOSED list of the error codes that name the limit of the day, by the
#: id of the template. Zoho Books names 45 for its plan's limit of the day,
#: 44 for each minute and 1070 for the calls at the same time
#: (https://www.zoho.com/books/api/v3/introduction/, read 2026-12-10). Each
#: other code of a 429 is :data:`LIMIT_BUSY`. This map is not a field of the
#: template, so ``connect.ops_hash`` never reads it.
DAILY_LIMIT_CODES: Mapping[str, frozenset[str]] = {"zoho_books": frozenset({"45"})}

#: The strict shape of a number in text: ASCII digits, an optional minus and
#: an optional decimal part. No leading zero, no comma, no exponent, no space.
PLAIN_NUMBER = re.compile(r"-?(?:0|[1-9][0-9]{0,29})(?:\.[0-9]{1,30})?")

#: The shape of a currency code that a total names.
CURRENCY_CODE = re.compile(r"[A-Z]{3}")

#: The strip of hidden characters that the caller gives.
Strip = Callable[[str], str]

#: The shape of a context value that the gateway sets on a call.
CONTEXT_VALUE = re.compile(r"[A-Za-z0-9_.-]{1,64}")


class AnswerRefused(ValueError):
    """An answer that the gateway cannot pass on. ``code`` names the reason."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ── Step 7: the host ────────────────────────────────────────────────────────


def check_host(template: Template, api_domain: object,
               client_hosts: Mapping[str, frozenset[str]]) -> str:
    """*api_domain* when it is a host of *template* (and of its client).

    Raises :class:`UntrustedHost`. A template that names a client takes its
    hosts from that client's list, so a token of a Metorite client goes only
    to that client's hosts (§2.1, §2.7).
    """
    if not isinstance(api_domain, str) or not api_domain:
        raise UntrustedHost("The connection names no API host")
    if template.host_suffix:
        # API-11 (§2.13): a host for each customer. The origin is ``https://``
        # plus a host that passes the one rule of the suffix, and nothing else.
        host = api_domain.removeprefix("https://")
        if host == api_domain or suffix_host(host, template.host_suffix) is None:
            raise UntrustedHost("The API host is not a host of the template")
        return api_domain
    if api_domain not in {origin for _, origin in template.hosts}:
        raise UntrustedHost("The API host is not a host of the template")
    client = template.sign_in.client
    if client and api_domain not in client_hosts.get(client, frozenset()):
        raise UntrustedHost("The API host is not a host of the client")
    return api_domain


def context_values(template: Template, provider_meta: Mapping[str, Any]) -> dict[str, str]:
    """The context value of each context key of *template*, from the row.

    Raises :class:`AnswerRefused` (``connection_incomplete``) for a key with
    no value, or a value that is not :data:`CONTEXT_VALUE`.
    """
    out: dict[str, str] = {}
    for key in template.context:
        value = provider_meta.get(key)
        if not isinstance(value, str) or not CONTEXT_VALUE.fullmatch(value):
            raise AnswerRefused("connection_incomplete")
        out[key] = value
    return out


def token_is_plain(token: object) -> bool:
    """True for a token of printable ASCII with no space, of at least
    :data:`MIN_SECRET` characters. A token with a CR, an LF or another control
    character never goes into a header."""
    return (isinstance(token, str) and len(token) >= MIN_SECRET
            and all(0x21 <= ord(ch) <= 0x7E for ch in token))


# ── Step 9: the credential remover ──────────────────────────────────────────


def _hidden_format(ch: str) -> bool:
    """True for a format character: category Cf (ZWJ, ZWNJ, the soft hyphen
    and the other zero-width marks) or a variation selector."""
    return (unicodedata.category(ch) == "Cf" or 0xFE00 <= ord(ch) <= 0xFE0F
            or 0xE0100 <= ord(ch) <= 0xE01EF)


def secret_forms(values: Iterable[str | None], scheme: str = "") -> tuple[str, ...]:
    """Each form of each credential value that a text may hold.

    The literal value, its ``quote_plus`` form (``+`` for a space), its
    JSON-escaped form, the value after the sign-in scheme, and its first and
    last :data:`SECRET_PART` characters, for a partial echo. :func:`scrub`
    matches each character of a form as itself or percent-encoded, in upper
    or lower case hex. So a value with every byte encoded, or only some,
    goes too. A value shorter than :data:`MIN_SECRET` is left out. The
    longest form comes first.
    """
    forms: set[str] = set()
    for value in values:
        if not value or len(value) < MIN_SECRET:
            continue
        forms.update((value, quote_plus(value), json.dumps(value)[1:-1]))
        if len(value) > SECRET_PART:
            forms.update((value[:SECRET_PART], value[-SECRET_PART:]))
        if scheme:
            forms.add(f"{scheme} {value}")
    return tuple(sorted((f for f in forms if f), key=lambda f: (-len(f), f)))


@functools.lru_cache(maxsize=256)
def _form_pattern(form: str) -> re.Pattern[str]:
    """*form* with each character as itself or as its percent-encoded bytes.
    A space also matches ``+``."""
    parts: list[str] = []
    for ch in form:
        encoded = "".join(f"%{b:02x}" for b in ch.encode("utf-8"))
        options = [re.escape(ch), re.escape(encoded)]
        if ch == " ":
            options.append(r"\+")
        parts.append("(?:" + "|".join(options) + ")")
    return re.compile("".join(parts), re.IGNORECASE)


def scrub(text: str, forms: Iterable[str]) -> str:
    """*text* with each form of :func:`secret_forms` replaced by
    :data:`REMOVED`.

    The match runs on a copy with each format character removed, so a
    zero-width joiner inside a token does not hide it. Each character of a
    form matches as itself or percent-encoded. The matched span goes from the
    ORIGINAL text, with the format characters inside it. Spans that overlap
    or touch become one :data:`REMOVED`.
    """
    shapes = tuple(forms)
    if not shapes or not text:
        return text
    keep = [i for i, ch in enumerate(text) if not _hidden_format(ch)]
    folded = "".join(text[i] for i in keep)
    spans: list[tuple[int, int]] = []
    for form in shapes:
        for found in _form_pattern(form).finditer(folded):
            if found.end() > found.start():
                spans.append((keep[found.start()], keep[found.end() - 1] + 1))
    if not spans:
        return text
    spans.sort()
    merged: list[list[int]] = [list(spans[0])]
    for start, end in spans[1:]:
        if start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    out: list[str] = []
    last = 0
    for start, end in merged:
        out.extend((text[last:start], REMOVED))
        last = end
    out.append(text[last:])
    return "".join(out)


def clean_text(text: object, forms: Iterable[str], strip: Strip,
               cap: int = MAX_MESSAGE) -> str:
    """Third-party text for an error: no hidden character, no credential, at
    most *cap* characters."""
    plain = strip(str(text or ""))
    return scrub(plain, tuple(forms))[:cap]


# ── Step 8: parse, strip, cap ───────────────────────────────────────────────


def parse(body: bytes, *, exact: bool = False) -> Any:
    """The JSON of *body*, or :class:`AnswerRefused` (``not_json``).

    ``NaN`` and ``Infinity`` are refused. With *exact*, each number with a
    decimal point is a :class:`Decimal`, so the total adds it with no float
    error.
    """
    def _no_constant(name: str) -> Any:
        raise ValueError(name)

    try:
        return json.loads(body, parse_constant=_no_constant,
                          parse_float=Decimal if exact else float)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise AnswerRefused("not_json") from None


def clean(value: Any, *, secret_fields: Iterable[str], forms: Iterable[str],
          strip: Strip) -> Any:
    """*value* with each hidden character and each credential form removed
    from each text and key, and each key of *secret_fields* removed.

    Raises :class:`AnswerRefused` (``too_deep``) past :data:`MAX_DEPTH`.
    """
    drop = frozenset(secret_fields)
    shapes = tuple(forms)

    def _dropped(key: Any) -> bool:
        # The key as the API sent it, and the key with no hidden character.
        return key in drop or strip(str(key)) in drop

    def _walk(node: Any, depth: int) -> Any:
        if depth > MAX_DEPTH:
            raise AnswerRefused("too_deep")
        if isinstance(node, str):
            return scrub(strip(node), shapes)
        if isinstance(node, list):
            return [_walk(item, depth + 1) for item in node]
        if isinstance(node, dict):
            return {scrub(strip(str(k)), shapes): _walk(v, depth + 1)
                    for k, v in node.items() if not _dropped(k)}
        return node

    return _walk(value, 0)


def size_of(value: Any) -> int:
    """The bytes of *value* as compact JSON, as the chat gets it."""
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                          default=str).encode("utf-8"))


def error_message(body: bytes, forms: Iterable[str], strip: Strip) -> str:
    """The ``message`` of an error answer of the API, cleaned, or empty."""
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError, RecursionError):
        return ""
    if not isinstance(data, dict) or not isinstance(data.get("message"), str):
        return ""
    return clean_text(data["message"], forms, strip)


def limit_kind(template_id: str, body: bytes) -> str:
    """:data:`LIMIT_DAILY` when the ``code`` of a 429 answer is in
    :data:`DAILY_LIMIT_CODES`, else :data:`LIMIT_BUSY` (task 6024).

    It reads the code only, and it answers one of two fixed words. No text of
    the API leaves this function."""
    codes = DAILY_LIMIT_CODES.get(template_id, frozenset())
    try:
        data = json.loads(body) if codes else None
    except (ValueError, UnicodeDecodeError, RecursionError):
        data = None
    code = data.get("code") if isinstance(data, dict) else None
    named = isinstance(code, int | str) and not isinstance(code, bool) and str(code) in codes
    return LIMIT_DAILY if named else LIMIT_BUSY


# ── The gateway total ───────────────────────────────────────────────────────


def plain_number(value: Any) -> Decimal | None:
    """*value* as a :class:`Decimal` when it is a plain number, else None.

    A JSON number is a number. A text is a number only when its whole shape
    is :data:`PLAIN_NUMBER`. A bool, a list, an object, ``None``, each other
    text, a value that is not finite, and a value whose exponent is past
    :data:`MAX_EXPONENT` are not numbers. It never raises.
    """
    number = _decimal(value)
    if number is None or not number.is_finite():
        return None
    if number and abs(number.adjusted()) > MAX_EXPONENT:
        return None
    return number


def _decimal(value: Any) -> Decimal | None:
    """*value* as a :class:`Decimal` by type, before the checks of
    :func:`plain_number`."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        return Decimal(repr(value))  # NaN and inf: plain_number refuses them
    if isinstance(value, str) and PLAIN_NUMBER.fullmatch(value):
        try:
            return Decimal(value)
        except InvalidOperation:
            return None
    return None


def currency_of(row: Mapping[str, Any], key: str) -> str:
    """The currency code of *row* under *key*: a code of
    :data:`CURRENCY_CODE`, ``unknown`` for any other value, or ``""`` when
    the mark names no currency key."""
    if not key:
        return ""
    code = row.get(key)
    return code if isinstance(code, str) and CURRENCY_CODE.fullmatch(code) else "unknown"


@dataclass
class Adder:
    """The sum of the pages of one total (§2.3a, decision d).

    API-10c-P: it keeps ONE sum for each currency. A list of more than one
    currency gives no one ``total``, and each currency has its own sum in
    ``currencies``. No currency is refused."""

    mark: Total
    total: Decimal = Decimal(0)
    records: int = 0
    numbers: int = 0
    not_numbers: int = 0
    pages_read: int = 0
    currencies: set[str] = field(default_factory=set)
    by_currency: dict[str, list[Any]] = field(default_factory=dict)

    def add_page(self, data: Any) -> int:
        """Add the items of one page. Returns the count of its items.

        Raises :class:`AnswerRefused` (``not_a_list``) when the page holds no
        list under the mark's key, and ``not_exact`` when the sum cannot
        stay exact in :data:`SUM_CONTEXT`.
        """
        items = data.get(self.mark.items) if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise AnswerRefused("not_a_list")
        self.pages_read += 1
        for item in items:
            self.records += 1
            row = item if isinstance(item, dict) else {}
            code = currency_of(row, self.mark.currency)
            if self.mark.currency:
                self.currencies.add(code)
            part = self.by_currency.setdefault(code, [Decimal(0), 0])
            part[1] += 1
            number = plain_number(row.get(self.mark.field))
            if number is None:
                self.not_numbers += 1
                continue
            self.numbers += 1
            try:
                self.total = SUM_CONTEXT.add(self.total, number)
                part[0] = SUM_CONTEXT.add(part[0], number)
            except ArithmeticError:
                raise AnswerRefused("not_exact") from None
        return len(items)

    def mixed(self) -> list[str] | None:
        """The sorted currencies when the pages hold more than one, else None."""
        return sorted(self.currencies) if len(self.currencies) > 1 else None

    def answer(self, *, incomplete: bool, stopped_by: str | None) -> dict[str, Any]:
        """The answer of the total. A total that a limit stopped has no
        ``total``: its sum so far is ``partial_total``. A list of more than
        one currency has no ``total`` and no ``partial_total``: each
        currency has its own sum in ``currencies``. Raises
        :class:`AnswerRefused` (``not_exact``) for a figure past
        :data:`MAX_FIGURE` characters."""
        mixed = len(self.currencies) > 1
        figure = None if mixed else _figure(self.total)
        currency = next(iter(self.currencies)) if len(self.currencies) == 1 else None
        return {
            "field": self.mark.field,
            "total": None if incomplete else figure,
            "partial_total": figure if incomplete else None,
            "currency": currency if currency != "unknown" else None,
            "currencies": [{"currency": code or None, "sum": _figure(part[0]), "records": part[1]}
                           for code, part in sorted(self.by_currency.items())],
            "mixed_currency": mixed,
            "pages_read": self.pages_read,
            "records": self.records,
            "numbers": self.numbers,
            "not_numbers": self.not_numbers,
            "incomplete": incomplete,
            "stopped_by": stopped_by,
        }


# ── The projection (API-10c-P) ──────────────────────────────────────────────


#: The types of a value that a projection keeps. A list or an object of a
#: kept field reads ``None``, so a nested record never rides on a kept field.
_SCALARS = (str, int, float, Decimal, bool)


def _scalar(value: Any) -> Any:
    return value if value is None or isinstance(value, _SCALARS) else None


def project(data: Any, projection: Projection) -> dict[str, Any]:
    """*data* cut to the projection: the list, and the top-level keys of
    ``projection.keep``. Each other top-level key goes.

    Each row becomes an object of the kept fields, in their order. A field
    that a row does not hold, and a field whose value is a list or an
    object, reads ``None``. A row that is not an object reads ``None`` in
    each field. Raises :class:`AnswerRefused` (``not_a_list``) when the
    answer holds no list under the key, so a projected op never passes on an
    unknown shape.
    """
    items = data.get(projection.items) if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise AnswerRefused("not_a_list")
    fields = projection.fields
    rows = [{f: _scalar(row.get(f)) for f in fields} if isinstance(row, dict)
            else dict.fromkeys(fields) for row in items]
    kept = {k: data[k] for k in projection.keep if k in data}
    return {**kept, projection.items: rows}


def table(data: dict[str, Any], projection: Projection) -> dict[str, Any]:
    """The projected *data* as ``{"columns": [...], "rows": [[...], ...]}``
    under the list key, with the kept top-level keys. Each field name goes
    once. The chat gets this form, and the size check measures it."""
    rows = data.get(projection.items) or []
    fields = projection.fields
    kept = {k: data[k] for k in projection.keep if k in data}
    return {**kept, projection.items: {"columns": list(fields),
                                       "rows": [[row.get(f) for f in fields] for row in rows]}}


# ── The summary walk (API-10c-P) ────────────────────────────────────────────

#: The age buckets of a summary, in the order of the answer. ``not_due`` is a
#: row whose date is after the as-of date. ``no_date`` is a row with no date,
#: and ``bad_date`` a row whose date does not parse. No row is dropped.
AGE_BUCKETS: tuple[str, ...] = (
    "not_due", "0_30", "31_60", "61_90", "over_90", "no_date", "bad_date")

#: The rule of the as-of date and of the time zone, as the answer says it.
AGE_RULE = (
    "Days past due = as_of minus the date of the row. as_of is the UTC date of the"
    " gateway clock when the walk starts. The API gives each date with no time zone,"
    " so near midnight a row can be one day off. 0_30 holds 0 to 30 days."
)

#: The strict shape of a date of a row.
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

#: The longest name of a group that an answer holds.
MAX_GROUP_NAME = 100

#: The label of a group whose key field is empty.
NO_GROUP = "(none)"


def age_bucket(value: Any, as_of: date) -> tuple[str, int | None]:
    """The bucket of a row whose date is *value*, and its days past due.

    The ONE rule of a bucket: the summary and the file both use it. A
    missing or empty date is ``no_date``. A date that is not ``YYYY-MM-DD``,
    or not a real day, is ``bad_date``. It never raises.
    """
    if value is None or value == "":
        return "no_date", None
    if not isinstance(value, str) or not ISO_DATE.fullmatch(value):
        return "bad_date", None
    try:
        days = (as_of - date.fromisoformat(value)).days
    except ValueError:
        return "bad_date", None
    if days < 0:
        return "not_due", days
    for most, name in ((30, "0_30"), (60, "31_60"), (90, "61_90")):
        if days <= most:
            return name, days
    return "over_90", days


def _group_text(value: Any) -> str:
    """The text of a group key or name: a string or a whole number, cut to
    :data:`MAX_GROUP_NAME`. Anything else is empty."""
    if isinstance(value, bool):
        return ""
    if isinstance(value, int | str):
        return str(value).strip()[:MAX_GROUP_NAME]
    return ""


@dataclass
class _Sum:
    rows: int = 0
    total: Decimal = Decimal(0)
    buckets: dict[str, Decimal] = field(default_factory=dict)


def _add(left: Decimal, right: Decimal) -> Decimal:
    try:
        return SUM_CONTEXT.add(left, right)
    except ArithmeticError:
        raise AnswerRefused("not_exact") from None


def _figure(value: Decimal) -> str:
    figure = format(value, "f")
    if len(figure) > MAX_FIGURE:
        raise AnswerRefused("not_exact")
    return figure


@dataclass
class _Currency:
    """The sums of one currency of a walk."""

    total: _Sum = field(default_factory=_Sum)
    numbers: int = 0
    not_numbers: int = 0
    buckets: dict[str, _Sum] = field(default_factory=lambda: {b: _Sum() for b in AGE_BUCKETS})


@dataclass
class Summarizer:
    """The sums of one summary walk (API-10c-P).

    It adds the number field *amount* of each row, for each currency, each
    group of *group* and each age bucket. A row whose field is not a plain
    number counts in ``not_numbers`` and in its bucket and group rows, with
    no amount. A row whose group key is empty is in the group
    :data:`NO_GROUP`. A row with no good currency code is in the currency
    ``unknown``. No row is dropped, and no currency is refused: each
    currency has ONE sum of its own.
    """

    summary: Summary
    items: str
    amount: str
    group: GroupBy
    as_of: date
    rows: int = 0
    numbers: int = 0
    not_numbers: int = 0
    pages_read: int = 0
    currencies: dict[str, _Currency] = field(default_factory=dict)
    groups: dict[tuple[str, str], _Sum] = field(default_factory=dict)
    names: dict[tuple[str, str], str] = field(default_factory=dict)

    def add_page(self, data: Any) -> int:
        """Add the rows of one projected page. Returns the count of its rows.

        Raises :class:`AnswerRefused` (``not_a_list``) when the page holds no
        list, and ``not_exact`` when a sum cannot stay exact."""
        rows = data.get(self.items) if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise AnswerRefused("not_a_list")
        self.pages_read += 1
        for item in rows:
            self.add_row(item if isinstance(item, dict) else {})
        return len(rows)

    def add_row(self, row: Mapping[str, Any]) -> None:
        self.rows += 1
        code = currency_of(row, self.summary.currency)
        money = self.currencies.setdefault(code, _Currency())
        number = plain_number(row.get(self.amount))
        if number is None:
            self.not_numbers += 1
            money.not_numbers += 1
        else:
            self.numbers += 1
            money.numbers += 1
        bucket = age_bucket(row.get(self.summary.age_from), self.as_of)[0] \
            if self.summary.age_from else ""
        key = (code, _group_text(row.get(self.group.key)))
        if key not in self.groups:
            self.groups[key] = _Sum()
            self.names[key] = _group_text(row.get(self.group.label)) or NO_GROUP
        group = self.groups[key]
        for part in (money.total, group, *((money.buckets[bucket],) if bucket else ())):
            part.rows += 1
            if number is not None:
                part.total = _add(part.total, number)
        if bucket and number is not None:
            group.buckets[bucket] = _add(group.buckets.get(bucket, Decimal(0)), number)

    def _buckets(self, money: _Currency) -> list[dict[str, Any]]:
        return [{"bucket": b, "rows": money.buckets[b].rows,
                 "sum": _figure(money.buckets[b].total)} for b in AGE_BUCKETS]

    def _top(self, code: str) -> list[dict[str, Any]]:
        mine = [(key, part) for key, part in self.groups.items() if key[0] == code]
        mine.sort(key=lambda kv: (-kv[1].total, kv[0][1]))
        return [{"key": key[1] or None, "name": self.names[key], "currency": code or None,
                 "rows": part.rows, "sum": _figure(part.total),
                 **({"buckets": {b: _figure(part.buckets[b]) for b in AGE_BUCKETS
                                 if b in part.buckets}} if self.summary.age_from else {})}
                for key, part in mine[:self.summary.top]]

    def answer(self, *, partial: bool, stopped_by: str | None) -> dict[str, Any]:
        """The sums, the buckets and the top list, for each currency.
        *partial* says that a bound stopped the walk, so the sums hold only
        the pages read. With one currency, ``sum``, ``currency`` and
        ``buckets`` give it at the top too. With more than one, they are
        None, and ``currencies`` holds one sum for each."""
        codes = sorted(self.currencies)
        blocks = [{"currency": code or None, "rows": self.currencies[code].total.rows,
                   "numbers": self.currencies[code].numbers,
                   "not_numbers": self.currencies[code].not_numbers,
                   "sum": _figure(self.currencies[code].total.total),
                   **({"buckets": self._buckets(self.currencies[code])}
                      if self.summary.age_from else {})}
                  for code in codes]
        one = blocks[0] if len(blocks) == 1 else None
        out: dict[str, Any] = {
            "field": self.amount,
            "by": self.group.word,
            # The text ``unknown`` names a block of ``currencies`` only. The
            # top-level currency is null for it, as in the gateway total.
            "currency": one["currency"] if one and one["currency"] != "unknown" else None,
            "sum": one["sum"] if one else ("0" if not blocks else None),
            "rows": self.rows,
            "numbers": self.numbers,
            "not_numbers": self.not_numbers,
            "currencies": blocks,
            "groups": len(self.groups),
            "top": [entry for code in codes for entry in self._top(code)],
            "pages_read": self.pages_read,
            "partial": partial,
            "stopped_by": stopped_by,
        }
        if self.summary.age_from:
            out.update({
                "as_of": self.as_of.isoformat(),
                "age_from": self.summary.age_from,
                "age_rule": AGE_RULE,
                "buckets": (one["buckets"] if one else
                            (self._buckets(_Currency()) if not blocks else None)),
            })
        return out


# ── The daily budget ────────────────────────────────────────────────────────


def daily_budget(template: Template) -> int:
    """Half of the API's daily cap, or :data:`DEFAULT_DAILY_BUDGET`."""
    per_day = template.limits.per_day
    if per_day is None:
        return DEFAULT_DAILY_BUDGET
    return max(1, per_day // 2)


def utc_day(now: datetime) -> tuple[str, int, int]:
    """The UTC day of *now*, the Unix time when its key ends, and the seconds
    to the next day.

    The key ends one hour after the day, so a clock that is a little behind
    never meets a key of the day before.
    """
    moment = now.astimezone(UTC)
    start = moment.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    left = max(1, int((end - moment).total_seconds()))
    return start.strftime("%Y-%m-%d"), int(end.timestamp()) + 3600, left


__all__ = [
    "AGE_BUCKETS",
    "AGE_RULE",
    "CONTEXT_VALUE",
    "DAILY_LIMIT_CODES",
    "DEFAULT_DAILY_BUDGET",
    "LIMIT_BUSY",
    "LIMIT_DAILY",
    "MAX_DEPTH",
    "MAX_EXPONENT",
    "MAX_FIGURE",
    "MIN_SECRET",
    "PLAIN_NUMBER",
    "REMOVED",
    "SECRET_PART",
    "SUM_CONTEXT",
    "Adder",
    "AnswerRefused",
    "Strip",
    "Summarizer",
    "age_bucket",
    "check_host",
    "clean",
    "clean_text",
    "context_values",
    "currency_of",
    "daily_budget",
    "error_message",
    "limit_kind",
    "parse",
    "plain_number",
    "project",
    "scrub",
    "secret_forms",
    "size_of",
    "table",
    "token_is_plain",
    "utc_day",
]
