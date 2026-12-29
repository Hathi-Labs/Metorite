"""The links to CRM records that a Studio write copies (WS-STU BRAIN-5g).

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, slice 5g-1, task 6882. The
reader of the values is ``record_values.py``, and the card is ``record_write.py``.

**The kinds.** A relation to ``crm.lead``, ``crm.contact``, ``crm.company`` or
``crm.deal`` copies, also by an older name (``studio_fields.core_kind_of``). Two fields
fit when the kinds and the ``many`` are equal. Each other link has no kind here, so it
never copies.

**Whose rights.** :func:`open_links` asks the open reader of the CRM as the workflow
owner. "Not found" and "not permitted" give the same answer. A fault raises, so nobody
reads it as "gone".

**Where.** The reader opens its own sessions. So only ``RecordValues.prepare`` calls it,
before the session of the card and before the transaction of the write.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from acb_common.db import bind_tenant, release_tenant
from acb_common.studio_fields import (
    CORE_CRM_TARGETS,
    CORE_TARGET_ALIASES,
    core_kind_of,
    core_record_kind,
)

#: The types whose value can be a link that copies. ``record_values.COPIES`` stays the
#: list of the plain types: two of those fit by type only, and a link asks :func:`fits`.
LINKS = frozenset({"relation"})
#: The most copied links of one step. One call of the CRM reader gives at most 100 rows
#: of one kind (``invoke.CORE_NAMES_CHUNK``).
LINKS_MAX = 100
#: The time of one :func:`open_links`, in seconds.
OPEN_BUDGET_S = 5.0


@dataclass(frozen=True)
class Linked:
    """What a card says of one open record. *title* is None with no name to show."""

    title: str | None
    hint: str


def link_kind(field: Any) -> str | None:
    """The CRM target that the relation *field* names, or None for each other field."""
    if field.type not in LINKS or field.lines is not None:
        return None
    # A bare name can be an object of the app. No CRM target is bare.
    target = core_kind_of(field.to)
    return target if target in CORE_CRM_TARGETS else None


def fits(target: Any, source: Any) -> bool:
    """True when a link of *source* copies to *target*."""
    kind = link_kind(target)
    return kind is not None and kind == link_kind(source) and target.many == source.many


def offer() -> dict[str, Any]:
    """What the picker of the editor needs to list only the links that :func:`fits`
    takes (BRAIN-5g-2): the types, and the kind of each name that a field can hold. An
    older name is there too, so the editor holds no list of names of its own."""
    kinds = {name: core_kind_of(name) for name in (*CORE_CRM_TARGETS, *CORE_TARGET_ALIASES)}
    return {"types": sorted(LINKS),
            "kinds": {name: kind for name, kind in sorted(kinds.items())
                      if kind in CORE_CRM_TARGETS}}


def refs_of(field: Any, value: Any) -> tuple[str, ...]:
    """One ``<kind>:<id>`` for each link of *value*, in order. An id that is no UUID
    gives ``<kind>:``, and no reader opens that."""
    kind = core_record_kind(str(link_kind(field)))
    out: list[str] = []
    for one in value if isinstance(value, list) else [value]:
        try:
            out.append(f"{kind}:{uuid.UUID(str(one['id']))}")
        except (KeyError, TypeError, ValueError):
            out.append(f"{kind}:")
    return tuple(out)


async def open_links(refs: Iterable[str], *, member: str, org: str) -> dict[str, Linked]:
    """Each of *refs* that *member* can open in *org* now. The others are not in the
    answer. It raises for a fault and after :data:`OPEN_BUDGET_S`.

    ⚠️ It opens its own sessions, so the caller holds none. *member* and *org* come
    from the stored run (R5)."""
    asked = [r for r in dict.fromkeys(refs) if not r.endswith(":")]
    if not asked:
        return {}
    token = bind_tenant(org)
    try:
        return await asyncio.wait_for(_open(asked, member, org), timeout=OPEN_BUDGET_S)
    finally:
        release_tenant(token)


async def _open(refs: list[str], member: str, org: str) -> dict[str, Linked]:
    from acb_auth import UserContext, UserRole
    from acb_auth.access import resolve_access_in_org
    from gateway.routes.studio.invoke import _core_source

    access = await resolve_access_in_org(member, org, strict=True)
    if not access.is_active:
        return {}
    user = UserContext(email=member, role=UserRole.EMPLOYEE, organization_id=org, access=access)
    hits = await _core_source("crm").open_refs(user, refs)
    return {f"{h.kind}:{h.id}": Linked(_name(h.title), str(h.hint or "")) for h in hits}


def _name(title: Any) -> str | None:
    """*title*, or None when the reader has no name for the record."""
    from gateway.retrieval.sources import _title
    from gateway.routes.workflows.record_write import title_or_none

    said = _title(title)
    return None if said == _title("") else title_or_none(said)
