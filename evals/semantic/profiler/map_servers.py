"""The fixture servers of the map arm (SEM-20e). Pure data, no I/O.

Each server holds entities with a KNOWN type of :data:`FAKE_TYPES`, or the
known type ``unmapped``. The list is a fake: the gateway holds no list in
SEM-20b, and SEM-20d plugs in the real one. Each key is an invented word, and
no value of a record is here. A field has a key and a type only. ``words`` are
the closed words of SEM-13b (``meaning``, ``unit``), which the state holds
only when ``connection.map_model`` is on.
"""

from __future__ import annotations

from dataclasses import dataclass, field

UNMAPPED = "unmapped"

#: The fake closed list: a type id and its meaning.
FAKE_TYPES: dict[str, str] = {
    "invoice": "A bill sent to a customer.",
    "company": "A firm that the org deals with.",
    "person": "One human.",
}


@dataclass(frozen=True, repr=False)
class MapEntity:
    key: str
    fields: tuple[tuple[str, str], ...]
    known: str
    #: field key -> closed words of that field
    words: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass(frozen=True, repr=False)
class MapServer:
    id: str
    entities: tuple[MapEntity, ...]


def _amount(key: str) -> dict[str, dict[str, str]]:
    return {key: {"meaning": "amount", "unit": "currency"}}


MAP_SERVERS: tuple[MapServer, ...] = (
    MapServer("mp-books", (
        MapEntity("billsout", (("grandsum", "currency"), ("issued", "date"), ("buyer", "string")),
                  "invoice", _amount("grandsum")),
        MapEntity("buyers", (("legalname", "string"), ("town", "string")), "company"),
        MapEntity("contacts", (("fullname", "string"), ("mailbox", "string")), "person"),
    )),
    MapServer("mp-crm", (
        MapEntity("accounts", (("legalname", "string"), ("sector", "string")), "company"),
        MapEntity("people", (("fullname", "string"), ("jobtitle", "string")), "person"),
        MapEntity("invoicelines", (("netsum", "currency"), ("duedate", "date")),
                  "invoice", _amount("netsum")),
    )),
    MapServer("mp-shop", (
        MapEntity("customers", (("fullname", "string"), ("mailbox", "string")), "person"),
        MapEntity("tapestry", (("woolkind", "string"), ("shelf", "string")), UNMAPPED),
        MapEntity("receipts", (("totalsum", "currency"), ("paidon", "date")),
                  "invoice", _amount("totalsum")),
    )),
    MapServer("mp-ops", (
        MapEntity("vendors", (("legalname", "string"), ("town", "string")), "company"),
        MapEntity("rotas", (("shiftname", "string"), ("crew", "string")), UNMAPPED),
    )),
)
