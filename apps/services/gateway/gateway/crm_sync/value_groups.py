"""The value groups of a CRM field, as pure rules (CRX rung 2b, task 6056).

Spec: ``project-docs/specs/crm_complete.md`` §5 2b. The store and the routes
are ``routes/crm/value_groups.py``.

PURE functions. This module reads no database and calls no model.

**Why.** A lead source is free text, so one source has many spellings and many
names. An admin puts the values that mean the same into one group, and
approves it. Each reader then counts the group as one thing.

**A spelling needs no approval, and a meaning does.** ``terms.value_key`` folds
the case, the spaces and the marks of a value (``crm_platform.md`` §18.16.6).
So two spellings of one value are one value, in a group and outside one. Two
different words are never one value before an admin says so.

**One row for each value.** :func:`rows_of` puts each stored value into exactly
one row: the row of its approved group, or a row of its own. The grouping shows
these rows, and :func:`counted` gives a filter the values of these same rows.
So the same question gives the same count, as a filter and as a group, and no
value is counted twice. A person who asks for one value of a group gets that
value. The rule of a short form (§18.16.6) reads the word of a total only, and
it picks one row. A list never uses it, because a list is a set of records.

**A saved filter keeps its meaning.** A screen and a saved view hold a token,
never a name alone: :func:`group_token` names a group by its id, and
:func:`value_token` names one value. So a rename changes no saved filter. A
group that is gone counts nothing, and its token still holds its last name. A
plain word is what a person types: it reads as a name, then as a value.

**The name of a group.** A value that equals the name of an approved group is
in that group, unless another group holds it. So a row never has the name of
another row.

**Outside data.** Strangers type some values on a web form. A value is data:
it is bound in SQL, it is never part of an instruction to a model, and
:func:`shown` cuts it to one short line before a screen or a chat draws it.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from gateway.crm_sync.terms import stands_for, value_key

#: The longest value that a group holds, and the longest name of a group. The
#: CHECKs of ``710_crm_value_groups.sql`` hold the same numbers.
VALUE_MAX = 120
LABEL_MAX = 60
#: The most values of one group, and the most groups of one field.
MEMBERS_MAX = 100
GROUPS_MAX = 50
#: The most values that "Suggest groups" asks about, the most leads first.
SUGGEST_VALUES = 40

PROPOSED = "proposed"
APPROVED = "approved"

#: The token of a group: ``group:<id>:<name>``. The name is for a person.
GROUP_TOKEN = re.compile(r"group:([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}):(.*)", re.S)
#: The start of the token of one value: ``value:<value>``.
VALUE_TOKEN = "value:"
#: The longest token. A saved view takes no longer filter value.
TOKEN_MAX = 200


@dataclass(frozen=True)
class GroupField:
    """One field that takes value groups. ``table`` and ``column`` are literals
    of this module, so SQL may hold them."""

    entity: str
    key: str
    label: str
    table: str
    column: str


#: Each field that takes groups. A field of another entity is one more row here.
FIELDS: Mapping[tuple[str, str], GroupField] = {
    (f.entity, f.key): f
    for f in (GroupField("leads", "lead_source", "Lead source", "crm_leads", "lead_source"),)
}


@dataclass(frozen=True)
class Group:
    """One stored group. ``members`` maps the key of a value to the value as a
    person wrote it."""

    id: str
    label: str
    label_norm: str
    state: str
    members: Mapping[str, str] = field(default_factory=dict)


@dataclass
class Row:
    """One row of a field: a group, or one value outside each group. ``values``
    holds the stored spellings with their records, the most records first."""

    name: str
    group: Group | None = None
    values: list[tuple[str, int]] = field(default_factory=list)

    @property
    def count(self) -> int:
        return sum(n for _v, n in self.values)


def shown(value: Any, limit: int = VALUE_MAX) -> str:
    """A stored value as one line of at most *limit* characters."""
    line = " ".join("".join(c if c.isprintable() else " " for c in str(value or "")).split())
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def approved(groups: Iterable[Group]) -> list[Group]:
    return [g for g in groups if g.state == APPROVED]


def owners(groups: Iterable[Group]) -> dict[str, Group]:
    """The key of each value → its group. The name of a group is a value of
    it, unless another group holds that value."""
    groups = list(groups)
    out = {key: g for g in groups for key in g.members}
    for g in groups:
        out.setdefault(g.label_norm, g)
    return out


def rows_of(distinct: Iterable[tuple[str, int]], groups: Iterable[Group]) -> list[Row]:
    """The rows of a field: one for each group of *groups*, also a group with
    no value, and one for each value outside them. A blank value has no row."""
    groups = list(groups)
    owner = owners(groups)
    rows: dict[str, Row] = {f"group:{g.id}": Row(g.label, g) for g in groups}
    for value, count in sorted(distinct, key=lambda d: (-d[1], d[0])):
        key = value_key(value)
        if not key:
            continue
        mine = owner.get(key)
        row = rows.setdefault(f"group:{mine.id}" if mine else f"value:{key}", Row(value))
        row.values.append((value, count))
    return list(rows.values())


def _word(name: str) -> str:
    """A name as a token holds it. A list of values splits at a comma, and the
    key of a value reads each mark as a space, so a comma goes as a space."""
    return " ".join(shown(name, 10_000).replace(",", " ").split())


def group_token(group: Group) -> str:
    return f"group:{group.id}:{_word(group.label)}"


def value_token(value: str) -> str:
    return f"{VALUE_TOKEN}{_word(value)}"


def pinned(asked: str, rows: Sequence[Row]) -> str:
    """A word of a filter as the token of what it means today, for a saved
    view. A token stays as it is, and so does a word that names nothing."""
    if GROUP_TOKEN.fullmatch(asked) or asked.startswith(VALUE_TOKEN):
        return asked
    key = value_key(asked)
    group = next((row.group for row in rows
                  if row.group is not None and row.group.label_norm == key), None)
    token = group_token(group) if group is not None else value_token(asked)
    return token if key and len(token) <= TOKEN_MAX else asked


def counted(asked: str, rows: Sequence[Row], *, loose: bool = False) -> list[str]:
    """The stored values that a filter on *asked* counts, the most records
    first. A token counts its group or its value, and nothing else. A plain
    word counts each value of the group of that name, else each spelling of
    that value. With none, the list is empty.

    *loose* is for a total: there a word may be a short form of one row."""
    token = GROUP_TOKEN.fullmatch(asked)
    if token is not None:
        return [v for row in rows if row.group is not None and row.group.id == token[1]
                for v, _n in row.values]
    one_value = asked.startswith(VALUE_TOKEN)
    key = value_key(asked.removeprefix(VALUE_TOKEN))
    if not key:
        return []
    if not one_value:
        for row in rows:
            if row.group is not None and row.group.label_norm == key:
                return [v for v, _n in row.values]
    same = [v for row in rows for v, _n in row.values if value_key(v) == key]
    if same or one_value or not loose:
        return same
    name = stands_for(asked, [row.name for row in rows if row.values])
    return [v for row in rows if row.name == name for v, _n in row.values]


def suggestions(
    found: Iterable[tuple[str, Sequence[str]]], *, values: Iterable[str],
    groups: Iterable[Group], dismissed: Iterable[Iterable[str]] = (),
) -> list[tuple[str, list[str]]]:
    """The groups of an answer that may be saved as suggestions.

    The answer is data, never an instruction. This drops a name that is empty,
    too long or taken, a value that the field does not hold, a value that a
    group holds already, and a value that two groups of the answer name. A
    group with fewer than two values left says nothing, so it drops too.

    *dismissed* holds the values of each suggestion that an admin dismissed. A
    group of the same values, or of some of them, is not suggested again. A
    group with one more value is a new suggestion."""
    groups = list(groups)
    taken = set(owners(groups))
    real = {value_key(v): v for v in values}
    refused = [frozenset(value_key(v) for v in names) for names in dismissed]
    found = [(shown(label, 10_000), list(dict.fromkeys(value_key(v) for v in names)))
             for label, names in found]
    named: dict[str, int] = {}
    for _label, keys in found:
        for key in keys:
            named[key] = named.get(key, 0) + 1
    out: list[tuple[str, list[str]]] = []
    labels = set(taken)
    for label, keys in found:
        kept = [key for key in keys if key in real and named[key] == 1 and key not in taken
                and len(real[key]) <= VALUE_MAX][:MEMBERS_MAX]
        name = value_key(label)
        if len(kept) < 2 or not name or len(label) > LABEL_MAX or name in labels:
            continue
        if any(refusal.issuperset(kept) for refusal in refused):
            continue
        if name in real and name not in kept:
            continue  # the name is a value that the answer left out of the group
        if len(groups) + len(out) >= GROUPS_MAX:
            break
        labels.add(name)
        out.append((label, [real[key] for key in kept]))
    return out


__all__ = [
    "APPROVED",
    "FIELDS",
    "GROUPS_MAX",
    "GROUP_TOKEN",
    "LABEL_MAX",
    "MEMBERS_MAX",
    "PROPOSED",
    "SUGGEST_VALUES",
    "TOKEN_MAX",
    "VALUE_MAX",
    "VALUE_TOKEN",
    "Group",
    "GroupField",
    "Row",
    "approved",
    "counted",
    "group_token",
    "owners",
    "pinned",
    "rows_of",
    "shown",
    "suggestions",
    "value_token",
]
