"""The URLs and the ``$filter`` text of the BC reader (§3.8.15.2).

No tool input reaches a URL as raw text:

- A company id of API v2.0 is a GUID. Anything else is refused.
- A company name of OData V4 doubles each ``'``, and then the reader
  percent-encodes it in the path.
- An entity name or a service name is letters, digits and ``_`` only.
- Each string literal of a ``$filter`` doubles each ``'``. The reader then
  percent-encodes the whole query value, so ``O'Brien & Co`` goes as
  ``'O''Brien & Co'`` and its ``&`` cannot start a second query key.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from urllib.parse import quote

from tally_bridge.bc.reader.errors import BcUnreadable

_GUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
INSTANCE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_FIELDS = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}(,[A-Za-z][A-Za-z0-9_]{0,63})*$")

API_ROOT = "api/v2.0"
ODATA_ROOT = "ODataV4"


class BadQuery(BcUnreadable, ValueError):
    """A value that the reader does not put into a URL. It is a ``BcError``,
    so a caller that catches ``BcError`` also catches it."""


def _name(value: str, what: str) -> str:
    if not isinstance(value, str) or not _NAME.match(value):
        raise BadQuery(f"{what} must be letters, digits and _ only.")
    return value


def _guid(value: str) -> str:
    if not isinstance(value, str) or not _GUID.match(value):
        raise BadQuery("An id of API v2.0 must be a GUID.")
    return value.lower()


def literal(value: str) -> str:
    """An OData string literal: ``'`` around the text, and each ``'`` doubled."""
    if not isinstance(value, str):
        raise BadQuery("A string literal needs text.")
    return "'" + value.replace("'", "''") + "'"


def _value(value: str | bool | int | date) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return literal(value)


def eq(field: str, value: str | bool | int | date) -> str:
    return f"{_name(field, 'A field')} eq {_value(value)}"


def ge(field: str, value: int | date) -> str:
    return f"{_name(field, 'A field')} ge {_value(value)}"


def gt(field: str, value: str | int) -> str:
    """``field gt value``, the filter of a cursor (§3.8.15.5, "The cursor")."""
    return f"{_name(field, 'A field')} gt {_value(value)}"


def le(field: str, value: int | date) -> str:
    return f"{_name(field, 'A field')} le {_value(value)}"


def contains(field: str, text: str) -> str:
    return f"contains({_name(field, 'A field')},{literal(text)})"


def startswith(field: str, text: str) -> str:
    return f"startswith({_name(field, 'A field')},{literal(text)})"


def all_of(parts: Iterable[str]) -> str:
    return " and ".join(f"({p})" for p in parts)


def any_of(parts: Iterable[str]) -> str:
    return " or ".join(f"({p})" for p in parts)


def api_companies_path(instance: str) -> str:
    return f"/{_name_instance(instance)}/{API_ROOT}/companies"


def api_path(instance: str, company_id: str, entity: str) -> str:
    """``/<instance>/api/v2.0/companies(<id>)/<entity>``."""
    return (
        f"/{_name_instance(instance)}/{API_ROOT}/companies({_guid(company_id)})/"
        f"{_name(entity, 'An entity name')}"
    )


def api_child_path(
    instance: str, company_id: str, entity: str, row_id: str, child: str
) -> str:
    """``.../companies(<id>)/<entity>(<row id>)/<child>``, such as the lines of
    one document."""
    return (
        f"{api_path(instance, company_id, entity)}({_guid(row_id)})/"
        f"{_name(child, 'An entity name')}"
    )


def odata_companies_path(instance: str) -> str:
    return f"/{_name_instance(instance)}/{ODATA_ROOT}/Company"


def odata_path(instance: str, company_name: str, service: str) -> str:
    """``/<instance>/ODataV4/Company('<name>')/<service name>``, encoded."""
    if not isinstance(company_name, str) or not company_name.strip():
        raise BadQuery("A company name is needed.")
    name = quote(company_name.replace("'", "''"), safe="")
    return (
        f"/{_name_instance(instance)}/{ODATA_ROOT}/Company('{name}')/"
        f"{_name(service, 'A service name')}"
    )


def _name_instance(instance: str) -> str:
    if not isinstance(instance, str) or not INSTANCE.match(instance):
        raise BadQuery("The server instance must be letters, digits, - and _ only.")
    return instance


def query_string(
    *,
    filter: str | None = None,
    select: str | None = None,
    top: int | None = None,
    orderby: str | None = None,
) -> str:
    """The query of one read, with each value percent-encoded.

    The keys keep their ``$``. Each value is encoded with no safe character,
    so a space is ``%20``, a quote is ``%27`` and an ``&`` is ``%26``.
    """
    parts: list[str] = []
    if filter:
        parts.append("$filter=" + quote(filter, safe=""))
    if select:
        if not _FIELDS.match(select):
            raise BadQuery("$select is field names split by commas.")
        parts.append("$select=" + quote(select, safe=","))
    if orderby:
        if not re.match(r"^[A-Za-z][A-Za-z0-9_]{0,63}( (asc|desc))?$", orderby):
            raise BadQuery("$orderby is one field name, and asc or desc.")
        parts.append("$orderby=" + quote(orderby, safe=""))
    if top is not None:
        if isinstance(top, bool) or not isinstance(top, int) or top < 1:
            raise BadQuery("$top is a whole number above 0.")
        parts.append(f"$top={top}")
    return "&".join(parts)
