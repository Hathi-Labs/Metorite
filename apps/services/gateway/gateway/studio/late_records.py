"""The Studio records that are late and wait on the member (WS-STU BRAIN-11).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-11.md``. The My Day source
``studio_late`` (``routes/shell/feed.py``) calls :func:`late_cards`. This module
writes no SQL and no words of a card. The store holds each rule of a record
(``objects_store.late_timers`` and ``late_records``).

* **One session, from the seam.** The store reads run in ONE ``tenant_session``
  for the org of the session (R5), under one deadline of
  :data:`STORE_BUDGET_S`. The org and the member come from the session, never
  from request input.
* **The first read is one statement.** With no timer that holds a late record of
  the member, the read ends there.
* **The rights come before the limits.** The first read lists up to
  ``objects_store.MAX_TIMER_LIST`` timers, before any right is known. A timer
  that the member may not read takes no place, and it never sets ``capped``. A
  full list gives one log line with a count, and so do the objects that
  :data:`MAX_OBJECT_WALKS` leaves out.
* **The app.** ``app_index.live_apps`` gives the apps of the member, and it
  leaves out a paused app and an install that the member does not see. An owned
  app with the status ``archived`` leaves here. ``invoke.connected_apps`` keeps
  the apps whose connections the member meets, by the rule of the door.
* **The running version decides.** The rule, the read action and the fields come
  from the published version for the owner, and from the installed version for a
  viewer. So a rule of a newer version gives a viewer nothing.
* **The viewer has no surface** (``package_host.viewer.row_viewer``). So no
  sensitive value leaves the store, also for the owner.
* **The linked name is read as the MEMBER, never as the owner of the app.** The
  session of the store closes first. Then :func:`_linked_names` asks the open
  reader of the owning app (``invoke.CORE_NAME_SOURCES``), under one limit of
  :data:`NAMES_BUDGET_S`. A record that the member cannot open gives no name,
  and nothing in the answer says that a link exists.

A fault or a timeout of the store raises, so the source reads ``failed``. A
fault of the names leaves the cards in place with no name.

Fences: ``tests/unit/test_feed_studio_late.py`` and
``tests/unit/test_feed_studio_late_r8.py`` (R8).
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from acb_common.studio_access import AccessChanged, Viewer
from acb_common.studio_fields import CORE_CRM_TARGETS, FieldSpec, core_kind_of, record_title
from acb_common.studio_rules import Rule

from gateway.db import tenant_session
from gateway.package_host.viewer import InstalledApp, row_viewer, version_app
from gateway.studio import app_index, objects_store
from gateway.studio.search import _reads_declared, _stop_if_cancelled

_log = get_logger("gateway.studio.late_records")

#: The most cards of one read, as each other source gives (``needs.PER_APP``). So
#: a card that the member dismissed makes room for the next one.
MAX_CARDS = 15
#: The most objects that give cards, and the most objects whose records one read
#: walks. Both count only an object that the member may read. All timers of an object
#: with one person field and one pause share a walk (task 6860).
MAX_LATE_OBJECTS = 10
MAX_OBJECT_WALKS = 30
#: Seconds for the statements of the store. Postgres ends a slow one.
STORE_BUDGET_S = 1.0
#: Seconds after :data:`STORE_BUDGET_S` that the outer limit waits, so the end of a
#: slow statement comes from Postgres and not from a cancel. The three budgets
#: together stay below the limit of one feed provider
#: (``feed.FEED_PROVIDER_TIMEOUT_S``).
STORE_GRACE_S = 0.2
#: Seconds for the names of all cards together.
NAMES_BUDGET_S = 0.5
#: The core targets that a card names: one CRM record or one task.
LINK_TARGETS: frozenset[str] = frozenset({*CORE_CRM_TARGETS, "task"})

#: A core record that a card names, as ``(core target, id)``.
Link = tuple[str, str]


@dataclass(frozen=True)
class LateCard:
    """One late record. ``linked`` is the name of its core record, or None. None
    also stands for a record that the member cannot open, so the two look alike."""

    package_id: str
    object_name: str
    record_id: str
    title: str
    due_at: str
    linked: str | None = None


@dataclass(frozen=True)
class LateFound:
    """What one read found. ``capped`` says that more records may wait."""

    cards: tuple[LateCard, ...]
    capped: bool


_NOTHING = LateFound((), False)


@dataclass(frozen=True)
class _Running:
    """An app as the member runs it: the viewer of its records, and the version
    that runs."""

    viewer: Viewer
    version: InstalledApp


async def _running_apps(db: Any, member: str, org: str, wanted: frozenset[str]) -> dict[str, _Running]:
    """The apps of *wanted* that *member* runs now, by package id."""
    # The one gate of the door. Lazy: the route module imports the store.
    from gateway.package_host.flags import package_host_allowed
    from gateway.routes.studio.invoke import connected_apps

    owned, installed = await app_index.live_apps(db, member, host=package_host_allowed(org))
    mine = [p for p in owned if str(p.id) in wanted and p.status != "archived"]
    mine += [a for a in installed if str(a.id) in wanted]
    out: dict[str, _Running] = {}
    for app in await connected_apps(db, member, org, mine):
        version = app if isinstance(app, InstalledApp) else version_app(
            str(app.id), app.live_version, app.manifest)
        if version is not None:
            # SHARE-1a: the roles of a member belong to one install.
            out[str(app.id)] = _Running(row_viewer(member, app, org), version)
    return out


def _running_rule(version: InstalledApp, timer: objects_store.LateTimer) -> Rule | None:
    """The rule of *timer* as *version* declares it, or None. The version must
    also declare a read action on the object, as the door needs, and the rule must
    hold the three keys of a late timer. It runs no statement."""
    if not _reads_declared(version.manifest, timer.object_name):
        return None
    rule = next((r for r in version.rules_of(timer.object_name) if r.name == timer.rule), None)
    if rule is None or rule.person is None or rule.warn_before is None or rule.pause is None:
        return None
    return rule


def _link(fields: Sequence[FieldSpec], data: Mapping[str, Any],
          objects: Iterable[str]) -> Link | None:
    """The core record that the card names: the value of the FIRST relation field
    that points to one CRM record or one task. *data* is what the member reads, so
    a hidden and a sensitive value give None, and no later field takes its place."""
    declared = frozenset(objects)
    for f in fields:
        if f.type != "relation" or f.many or f.lines is not None:
            continue
        target = core_kind_of(f.to, declared)
        if target not in LINK_TARGETS:
            continue
        value = data.get(f.key)
        rid = value.get("id") if isinstance(value, Mapping) else None
        try:
            return str(target), str(uuid.UUID(str(rid)))
        except ValueError:
            return None
    return None


async def _read_store(org: str, member: str) -> tuple[list[tuple[LateCard, Link | None]], bool]:
    """The cards of *member*, each with its link, and whether more may wait."""
    deadline = time.monotonic() + STORE_BUDGET_S

    def left() -> float:
        return deadline - time.monotonic()

    async with tenant_session(org) as db:
        timers, full = await objects_store.late_timers(db, Viewer(member), budget_s=left())
        if full:
            # An operator reads it. The member hears nothing of a timer whose app
            # does not run for them.
            _log.warning("studio.late_records.list_full", timers=len(timers))
        if not timers:
            return [], False
        apps = await _running_apps(db, member, org, frozenset(t.package_id for t in timers))
        # The rights come before the limits. A timer of an app that does not run for
        # the member, and one that gives no record, takes no place.
        mine: dict[str, tuple[objects_store.LateTimer, list[Rule]]] = {}
        for timer in timers:
            app = apps.get(timer.package_id)
            rule = None if app is None else _running_rule(app.version, timer)
            if rule is not None:
                mine.setdefault(timer.object_id, (timer, []))[1].append(rule)
        due: dict[tuple[str, str, str], str] = {}
        walked, given, capped = 0, 0, False
        for place_no, (timer, rules) in enumerate(mine.values()):
            if walked == MAX_OBJECT_WALKS:
                _log.warning("studio.late_records.walks_full", objects=len(mine) - place_no)
                break
            app = apps[timer.package_id]
            read = await objects_store.late_records(
                db, app.viewer, timer, rules, app=app.version, limit=MAX_CARDS, budget_s=left())
            if read is None:
                continue
            walked += 1
            found, more = read
            if not found:
                continue
            if given == MAX_LATE_OBJECTS:
                capped = True  # the member reads this record, so it is no secret
                break
            given += 1
            capped = capped or more
            # Two late timers of one record give one card, with the oldest due time.
            due.update({(timer.package_id, timer.object_name, rec.record_id): rec.due_at
                        for rec in found})
        chosen = sorted(due, key=lambda place: (due[place], place))
        capped = capped or len(chosen) > MAX_CARDS
        chosen = chosen[:MAX_CARDS]
        cards: dict[tuple[str, str, str], tuple[LateCard, Link | None]] = {}
        for pid, name in dict.fromkeys(place[:2] for place in chosen):
            app = apps[pid]
            obj = await objects_store.get_object_by_name(db, name, package_id=pid)
            if obj is None:
                continue
            try:
                records = await objects_store.read_records_by_id(
                    db, obj.id, [p[2] for p in chosen if p[:2] == (pid, name)],
                    package_id=pid, viewer=app.viewer, budget_s=left())
            except AccessChanged:
                continue  # SHARE-1a: a publish between the two reads, so no card
            fields = app.version.project(obj).fields
            for record in records:
                data = app.version.project_record(name, record).data
                rid = str(record.id)
                title = record_title(fields, data) or f"A record of {obj.label or obj.name}"
                cards[(pid, name, rid)] = (
                    LateCard(pid, name, rid, title, due[(pid, name, rid)]),
                    _link(fields, data, app.version.object_names))
    # A record that the second read did not give is not one that the member opens.
    return [cards[place] for place in chosen if place in cards], capped


async def _linked_names(user: Any, org: str, links: Iterable[Link]) -> dict[Link, str]:
    """The names of *links* that *user* may open, through the reader of each
    owning app, as the action door reads them (REL-R4a). *user* is the member of
    the session, never the owner of the app. A link with no name is not in the
    answer, and the log names no link. A sandbox caller reads nothing."""
    # Lazy: the route module imports the store.
    from gateway.routes.studio import flags, invoke

    wanted = dict.fromkeys(links)
    if not wanted or getattr(user, "sandbox", None) is not None or not flags.core_names_allowed(org):
        return {}
    deadline = time.monotonic() + NAMES_BUDGET_S
    refs: dict[str, dict[str, Link]] = {}
    for target, rid in wanted:
        key, kind = invoke.CORE_NAME_SOURCES[target]
        refs.setdefault(key, {})[f"{kind}:{rid}"] = (target, rid)
    out: dict[Link, str] = {}
    for key, mine in refs.items():
        left = deadline - time.monotonic()
        if left <= 0:
            break
        try:
            hits = await invoke._core_read(invoke._core_source(key), user, list(mine), left, key=key)
        except Exception as exc:  # the names never fail the cards
            _stop_if_cancelled(exc)
            _log.warning("studio.late_records.names_failed", error=type(exc).__name__, source=key)
            continue
        if hits is None:
            break  # the budget is spent
        for hit in hits:
            link = mine.get(f"{hit.kind}:{hit.id}")
            if link is not None and hit.title:
                out[link] = str(hit.title)
    return out


async def late_cards(user: Any) -> LateFound:
    """The late records that wait on *user*, at most :data:`MAX_CARDS`, the oldest
    due first. A session with no org or no member address reads nothing."""
    org = str(getattr(user, "organization_id", None) or "")
    member = str(getattr(user, "email", "") or "").strip().lower()
    if not org or "@" not in member:
        return _NOTHING
    # The deadline of the store reads binds each statement in Postgres. This one
    # binds the wait for a connection and the read of the apps too.
    async with asyncio.timeout(STORE_BUDGET_S + STORE_GRACE_S):
        found, capped = await _read_store(org, member)
    names = await _linked_names(user, org, (link for _, link in found if link is not None))
    return LateFound(tuple(
        LateCard(c.package_id, c.object_name, c.record_id, c.title, c.due_at,
                 None if link is None else names.get(link))
        for c, link in found), capped)
