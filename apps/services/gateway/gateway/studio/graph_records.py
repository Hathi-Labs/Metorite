"""The Studio records that the graph opens, as the member (WS-STU BRAIN-7).

Spec: ``project-docs/specs/ai_studio.md`` §14 BRAIN-7 and
``knowledge_graph.md`` §4.1 and §6. ``retrieval/sources._studio_opened`` calls
:func:`open_records` with the ids of the ``studio_record`` neighbours.

**The rule is the rule of the door.** A member opens a record when all of
these hold:

* the member OWNS the package, and it has a published version and is not
  paused (STU-RUN-2, J3a), or the member sees an INSTALL of the app while
  ``PACKAGE_HOST_ORGS`` holds the org (J2a);
* that version declares a read of the object: ``object:<name>.list`` or
  ``.get``;
* its ``shell.search`` names the object. That is the author's yes to a find
  (C5a), and an object that it does not name shows in no answer;
* the member meets each connection that the version needs (I1a), as at the
  door;
* the row rules of the object read the record for the member (C8a), with the
  roles of the member on that install (SHARE-1a, ``viewer.row_viewer``).

**What a record names.** :attr:`OpenRecord.names` holds the core records that
the record names, in the fields that THIS member reads. A key that the row
rules hide, and a key that the installed version does not declare, give
nothing. SHARE-2c: a sensitive field gives nothing to any member. The viewer names
no surface, and ``core_refs`` skips the field. ``kb_entities/visibility.shown_links`` shows an edge only with this
evidence. So an edge never tells a member the value of a hidden field.

**No answer is an oracle.** A hidden, a missing and a foreign record all give
nothing. An error of one object leaves its records out, with the error type in
the log. This module writes no SQL.

Fences: ``tests/unit/test_kg_studio_records.py`` and
``tests/unit/test_kg_studio_records_r8.py`` (R8).
"""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any

from acb_common import get_logger
from acb_common.studio_access import Viewer
from acb_common.studio_fields import core_refs, record_title

from gateway.db import tenant_session as _tenant_session
from gateway.package_host.viewer import row_viewer
from gateway.studio import objects_store
from gateway.studio.reach import live_package, reach_package
from gateway.studio.search import (
    _reads_declared,
    _stop_if_cancelled,
    chat_rules,
    search_objects,
)

_log = get_logger("gateway.studio.graph_records")

#: Seconds for the whole read. The related step gives all its reads 1 s.
BUDGET_S = 0.8


@dataclass(frozen=True)
class OpenRecord:
    """One record that the member can open."""

    record_id: str
    package_id: str
    package_name: str
    object_label: str
    title: str
    updated_at: datetime | None
    #: The core records that it names, as ``<node kind>:<id>``.
    names: frozenset[str]
    #: The rules of the app for the chat, or "" (``search.chat_rules``, task 6984).
    rules: str = ""
    #: True when the member does not own the app (SHARE-1c-5). It comes from the
    #: check of the reader (``is_viewer``), never from a record. True when not known.
    other_member: bool = True


def _object_names(manifest: Any) -> frozenset[str]:
    objects = manifest.get("objects") if isinstance(manifest, dict) else None
    return frozenset(o["name"] for o in objects or ()
                     if isinstance(o, dict) and isinstance(o.get("name"), str))


async def running_app(db: Any, member: str, org: str | None, pid: str) -> tuple[Any, bool] | None:
    """The package *pid* as *member* runs it, with True for a viewer of an
    install, or None. ``reach.reach_package`` holds the one rule. A value of a
    record in a workflow step reads through it too (``record_values.py``)."""
    reach = await reach_package(db, member, org, pid)
    if reach is None or reach.paused:
        return None
    found: Any = reach.app if reach.owned is None else await live_package(db, reach.owned)
    if found is None:
        return None
    # The one gate of the door. Lazy: the route module imports the store.
    from gateway.routes.studio.invoke import _needs_connection

    if await _needs_connection(db, member, found.manifest, "", org=org,
                               install=reach.app) is not None:
        return None
    return found, reach.owned is None


async def _app(db: Any, member: str, org: str | None, pid: str) -> tuple[Any, bool] | None:
    """:func:`running_app`, for an app whose search names an object."""
    found = await running_app(db, member, org, pid)
    return found if found is not None and search_objects(found[0].manifest) else None


async def _read_object(db: Any, package: Any, is_viewer: bool, name: str, ids: list[str],
                       who: Viewer, left: float) -> list[OpenRecord]:
    """The records *ids* of the object *name* of one app, as *who* reads them."""
    declared = _object_names(package.manifest)
    if (name not in declared or name not in search_objects(package.manifest)
            or not _reads_declared(package.manifest, name)):
        return []
    obj = await objects_store.get_object_by_name(db, name, package_id=package.id)
    if obj is None:
        return []
    records = await objects_store.read_records_by_id(
        db, obj.id, ids, package_id=package.id, viewer=who, budget_s=left)
    if is_viewer:
        obj = package.project(obj)
        records = [package.project_record(name, r) for r in records]
    label = str(obj.label or obj.name)
    return [OpenRecord(
        record_id=str(r.id), package_id=str(package.id), package_name=str(package.name or ""),
        object_label=label, title=record_title(obj.fields, r.data) or label,
        updated_at=r.updated_at, names=core_refs(obj.fields, r.data, declared),
        other_member=is_viewer,
    ) for r in records]


async def open_records(user: Any, ids: list[str]) -> list[OpenRecord]:
    """The records of *ids* that *user* can open, or ``[]`` with the org off
    ``GRAPH_STUDIO_ORGS``. Each id is a UUID. The member and the org come from
    the session, never from request input (R5)."""
    from gateway.kb_entities import graph

    org = getattr(user, "organization_id", None)
    member = str(getattr(user, "email", "") or "").strip().lower()
    if not ids or "@" not in member or not graph.studio_allowed(org):
        return []
    deadline = time.monotonic() + BUDGET_S
    out: list[OpenRecord] = []
    async with _tenant_session() as db:
        groups: dict[tuple[str, str], list[str]] = {}
        for place in await objects_store.record_places(db, ids):
            groups.setdefault((place.package_id, place.object_name), []).append(place.record_id)
        apps: dict[str, tuple[Any, bool] | None] = {}
        for (pid, name), mine in groups.items():
            if deadline - time.monotonic() <= 0:
                break
            try:
                async with db.begin_nested():
                    if pid not in apps:
                        apps[pid] = await _app(db, member, org, pid)
                    app = apps[pid]
                    left = deadline - time.monotonic()
                    if app is not None and left > 0:
                        # SHARE-1a: the roles of a member belong to one install.
                        read = await _read_object(db, *app, name, mine,
                                                  row_viewer(member, app[0], org), left)
                        rules = chat_rules(org, app[0].manifest)
                        out += [replace(r, rules=rules) for r in read]
            except Exception as exc:  # one object never fails the others
                _stop_if_cancelled(exc)
                _log.warning("studio.graph_records.read_failed", error=type(exc).__name__)
    return out
