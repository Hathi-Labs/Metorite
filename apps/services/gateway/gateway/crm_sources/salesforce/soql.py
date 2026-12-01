"""The SOQL text and the query URL of the Salesforce mirror (``crm_connectors.md`` §4.3).

Each function here is pure. Only this module writes SOQL text, and it writes
it from three kinds of value:

* a name that passed :func:`objects.is_name`,
* a time, rendered from a ``datetime`` as ``YYYY-MM-DDThh:mm:ssZ``,
* a record id that passed :data:`RECORD_ID`.

Each builder checks its values again, so a caller that forgot a check gets a
``ValueError`` and no query. No text of a record, a member or a model ever
enters a query. The adapter never copies the ``+0000`` time of an answer into
a query: it parses the time first, and this module renders it again.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import UTC, datetime
from urllib.parse import quote, urlencode

from gateway.crm_sources.salesforce.objects import is_name

#: The longest query URL, URL-encoded, that the adapter sends (§4.3).
#: Salesforce refuses a GET URL near 16 KB.
MAX_URL_BYTES = 12_000

#: The shape of a record id literal (§4.3 and the API-11 template).
RECORD_ID = re.compile(r"[A-Za-z0-9]{15}(?:[A-Za-z0-9]{3})?")

#: A time of an answer: ``2026-01-02T03:04:05.000+0000``, or with ``Z`` or
#: ``+00:00``. A value off this shape is not a time.
_ANSWER_TIME = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?"
    r"(Z|[+-]\d{2}:?\d{2})")

#: The two query endpoints. ``queryAll`` returns the deleted rows and the
#: archived activities too.
ENDPOINTS: frozenset[str] = frozenset({"query", "queryAll"})


def is_record_id(value: object) -> bool:
    """True for a record id that a query may hold as a literal."""
    return isinstance(value, str) and RECORD_ID.fullmatch(value) is not None


def name(value: object) -> str:
    """*value* when it is a name of the shape of §4.3, else ``ValueError``."""
    if not isinstance(value, str) or not is_name(value):
        raise ValueError("a name is off its shape")
    return value


def record_id(value: object) -> str:
    """*value* when it is a record id, else ``ValueError``."""
    if not isinstance(value, str) or not is_record_id(value):
        raise ValueError("a record id is off its shape")
    return value


def time_literal(value: datetime) -> str:
    """A SOQL time literal: the UTC time as ``YYYY-MM-DDThh:mm:ssZ``.

    A time with no zone raises ``ValueError``, because it names no instant.
    The fraction of a second is dropped. Salesforce keeps whole seconds."""
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("a time literal needs a time with a zone")
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value: object) -> datetime | None:
    """The time of an answer value, in UTC, or ``None`` for any other value."""
    if not isinstance(value, str):
        return None
    found = _ANSWER_TIME.fullmatch(value)
    if found is None:
        return None
    zone = found.group(8)
    zone = "+00:00" if zone == "Z" else (zone if ":" in zone else f"{zone[:3]}:{zone[3:]}")
    fraction = (found.group(7) or "0").ljust(6, "0")
    text = (f"{found.group(1)}-{found.group(2)}-{found.group(3)}T{found.group(4)}:"
            f"{found.group(5)}:{found.group(6)}.{fraction}{zone}")
    try:
        return datetime.fromisoformat(text).astimezone(UTC)
    except ValueError:
        return None


def keyset_clause(keyset: str, since: datetime | None, after_id: str | None) -> str | None:
    """The WHERE part of a keyset read, or ``None`` for the first page.

    * Keyset ``Id``: ``Id > 'X'``.
    * A time keyset, with a last id: rows after the pair (time, id).
    * A time keyset, with no last id: rows at or after the time. A run that
      starts from a stored time reads that second again, and the caller
      drops the rows it has.
    """
    field = name(keyset)
    if field == "Id":
        return None if after_id is None else f"Id > '{record_id(after_id)}'"
    if since is None:
        if after_id is not None:
            raise ValueError("a time keyset with a last id needs a time")
        return None
    at = time_literal(since)
    if after_id is None:
        return f"{field} >= {at}"
    return f"({field} > {at} OR ({field} = {at} AND Id > '{record_id(after_id)}'))"


def ids_clause(ids: Sequence[str]) -> str:
    """``Id IN ('a','b')`` over *ids*. Each id must pass :data:`RECORD_ID`."""
    if not ids:
        raise ValueError("an id list is empty")
    return "Id IN (" + ",".join(f"'{record_id(i)}'" for i in ids) + ")"


def order_by(keyset: str) -> str:
    """The order of a keyset read: the keyset field, then ``Id``."""
    field = name(keyset)
    return "Id ASC" if field == "Id" else f"{field} ASC,Id ASC"


def select(
    fields: Sequence[str],
    sobject: str,
    *,
    where: Sequence[str] = (),
    order: str | None = None,
    limit: int | None = None,
) -> str:
    """One SOQL text. *where* holds clauses that a function of this module
    built, joined with ``AND``. ``fields`` may be ``("COUNT()",)``."""
    if list(fields) == ["COUNT()"]:
        chosen = "COUNT()"
    else:
        if not fields:
            raise ValueError("a query selects at least one field")
        chosen = ",".join(name(f) for f in fields)
    text = f"SELECT {chosen} FROM {name(sobject)}"
    if where:
        text += " WHERE " + " AND ".join(where)
    if order is not None:
        text += f" ORDER BY {order}"
    if limit is not None:
        if isinstance(limit, bool) or not isinstance(limit, int) or not 0 < limit <= 2000:
            raise ValueError("a limit is from 1 to 2000")
        text += f" LIMIT {limit}"
    return text


def query_url(origin: str, endpoint: str, soql_text: str, *, version: str) -> str:
    """The URL of one query on *origin*, a host that passed the API-11 rule."""
    if endpoint not in ENDPOINTS:
        raise ValueError("an endpoint is not a query endpoint")
    return f"{origin}/services/data/{version}/{endpoint}?" + urlencode(
        {"q": soql_text}, quote_via=quote)


def fits(url: str) -> bool:
    """True when the URL-encoded *url* is at most :data:`MAX_URL_BYTES`."""
    return len(url.encode("ascii")) <= MAX_URL_BYTES


__all__ = [
    "ENDPOINTS",
    "MAX_URL_BYTES",
    "RECORD_ID",
    "fits",
    "ids_clause",
    "is_record_id",
    "keyset_clause",
    "name",
    "order_by",
    "parse_time",
    "query_url",
    "record_id",
    "select",
    "time_literal",
]
