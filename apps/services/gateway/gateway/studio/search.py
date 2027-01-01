"""Company search over the records of Studio apps (WS-STU C5a, ``ai_studio.md`` §14 C5).

The ``studio`` source of ``retrieval/sources.py`` calls :func:`search_records`.
It is a lexical search at query time. It has no index, no vector and no sweep,
so a record is found as soon as its write commits.

**What it reads.** An app opts in with ``shell.search``, a list of object
names in its manifest. The search reads ONLY those objects. The manifest is
that of the PUBLISHED version, for the owner too (STU-RUN-2,
``packages_store.list_live_packages``), so a draft changes no search. It reads them for
the packages that the member OWNS, and for the apps that the member has
INSTALLED while ``PACKAGE_HOST_ORGS`` holds the org. This is the rule of the
action door (``routes/studio/invoke.py::_check``). A paused package of the
member is skipped, as the door refuses its actions.

**An app that says nothing (BRAIN-6, task 6539).** While
``STUDIO_SEARCH_DEFAULT_ORGS`` holds the org, an app with no ``shell.search``
key joins too: :func:`_default_objects` picks its objects from the manifest.
An empty list is still a no. An app with a list comes first, in the caps and in
the read order. The graph asks :func:`search_objects`, so it opens no such app.
The choice never reads a ``sensitivity``. A sensitive field takes its place
among the objects and the fields, and the store then refuses it. So the hits of
the other fields are the same with a level and without one.

**One reader.** Each read goes through ``objects_store.query_records`` with a
``Viewer`` of the session member. The store joins the row rules (C8a) into its
one statement. This module writes no SQL and builds no second predicate. A
record that the member cannot open is never returned. The fence is
``tests/unit/test_studio_row_rules.py::test_each_call_of_the_six_passes_a_viewer``.

**The words.** A filter is a list of AND conditions, so one query runs for
each text field. The fields are the ``text`` and ``email`` fields of the
object, at most :data:`MAX_FIELDS`, each with the ``contains`` op. A field that
the store refuses (not indexed, hidden from the member) is skipped.

**The snippet.** The title and the snippet come ONLY from those text fields
of the searched objects. For a viewer of an install they
come only from the fields that the installed version declares
(``InstalledApp.project_record``). Row rules and hidden keys of C8a apply.
SHARE-2c: the viewer has the surface ``search``, so the store refuses the filter
on a sensitive field and leaves its value out, for the owner too.

**A viewer reads only what the door lets it read.** For an installed app, an
object is searched only when the INSTALLED manifest declares a read action on
it: ``object:<name>.list`` or ``object:<name>.get``. Without one, the door
refuses the read (``not_declared``), so the search shows no record of it.

**The connections (I1a).** The door refuses each action of an app whose
connection the member does not have. So the search reads no such app, with a
list or without one: ``invoke.connected_apps`` asks the one rule of the door,
behind ``STUDIO_CONNECTION_GATE_ORGS``. C5a did not ask it before BRAIN-6. The
test runs before the caps, so a closed app takes no place.

**Limits.** At most :data:`PER_PACKAGE` records for each package, at most
*k* in all, and at most :data:`MAX_PACKAGES` packages. The owner gets at most
:data:`MAX_PACKAGES` minus :data:`INSTALLED_SHARE` of them when installs
exist, so an owner of many apps still reaches the installs.

**Time.** One clock of :data:`BUDGET_S` starts BEFORE the packages load.
It is lower than the 1.5 s that the route gives a source. The route gives a
source ``min(1.5 s, time left)``, and hands that time over (``budget_s``,
``Source.timed``). The clock takes :data:`BUDGET_SHARE` of it, so the search
stops before the route cancels it. BRAIN-6: the apps with a list are read
first, so slow default apps never cost their hits.

**A slow or failed read of one search does not cancel a statement from
outside.** (One exception: a member who leaves, or a stall of the database
longer than the spare time, cancels the search. ``_stop_if_cancelled`` handles
that cancel, and the search stops at once with no hit.) Each
statement passes the time that is left to ``query_records`` (``budget_s``),
and the store sets the ``statement_timeout`` of that statement. A timeout
ends in a SAVEPOINT, so the session stays usable and its commit succeeds.
Any error of one statement or one package is logged (the type only), that
read is skipped, and the hits found so far come back. One package never
fails the search.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from acb_common import get_logger
from acb_common.studio_access import SURFACE_SEARCH, Viewer
from acb_common.studio_flags import app_index_on
from acb_common.studio_manifest import parse_uses, skill_rules
from acb_common.studio_query import TIMEOUT as QUERY_TIMEOUT

from gateway.db import tenant_session as _tenant_session
from gateway.studio import app_index, objects_store

_log = get_logger("gateway.studio.search")

#: The most records that one package gives.
PER_PACKAGE = 5
#: The most packages that one search reads.
MAX_PACKAGES = 10
#: Places kept for installed apps when the member has any. The owner takes the rest.
INSTALLED_SHARE = 4
#: The most objects of one package that one search reads.
MAX_OBJECTS = 3
#: The most text fields of one object that one search asks.
MAX_FIELDS = 4
#: The most hits in all, whatever *k* is.
MAX_TOTAL = 20
#: Seconds for the whole read. The route gives the source 1.5 s.
BUDGET_S = 1.2
#: The part of the time of the route that the search uses: 1.2 s of its 1.5 s.
#: The rest covers the end of the last read and the commit.
BUDGET_SHARE = 0.8
#: The text types that the search asks.
TEXT_TYPES = frozenset({"text", "email"})

_SPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class Found:
    """One record that matched. It carries the package and the object, so a
    follow-up read goes through the door."""

    package_id: str
    package_name: str
    object_name: str
    record_id: str
    title: str
    snippet: str
    updated_at: datetime | None
    #: The rules of the app for the chat, or "" (task 6984). See :func:`chat_rules`.
    rules: str = ""
    #: True when the member does not own the app (SHARE-1c-5). It comes from the
    #: check of the reader (``is_viewer``), never from a record. True when not known.
    other_member: bool = True


def chat_rules(org: str | None, manifest: Any) -> str:
    """The rules that go to the chat with each record of the app of *manifest*, or "" (BRAIN-1
    point 13, task 6984). ``studio_record_list`` gives them with a read, behind the same flag,
    ``STUDIO_APP_INDEX_ORGS``. A hit holds text fields of a record, so it carries them too."""
    return skill_rules(manifest) if app_index_on(org) else ""


def search_objects(manifest: Any) -> list[str]:
    """Each object name of ``shell.search`` of *manifest*, the author's yes to
    a find. Fails closed. The graph asks it too (BRAIN-7), with no cut. ⚠️ Never
    add the default of BRAIN-6 here, or the graph opens an app that said nothing."""
    shell = manifest.get("shell") if isinstance(manifest, dict) else None
    named = shell.get("search") if isinstance(shell, dict) else None
    if not isinstance(named, list):
        return []
    return [n for n in named if isinstance(n, str)]


def _says_nothing(manifest: Any) -> bool:
    """BRAIN-6. True when *manifest* has no ``shell.search`` key. An empty list
    is the author's no. A shape that is not a manifest gives False (fail closed)."""
    if not isinstance(manifest, dict):
        return False
    shell = manifest.get("shell")
    return shell is None or (isinstance(shell, dict) and "search" not in shell)


def _default_objects(manifest: Any) -> list[str]:
    """BRAIN-6. The objects that a search reads in an app that says nothing: the
    first :data:`MAX_OBJECTS` objects of *manifest* with a single ``text`` field
    and a declared read, for the owner too. The notes of another object
    (``notes_of``) are left out. It never looks at a ``sensitivity``."""
    objects = manifest.get("objects") if _says_nothing(manifest) else None
    found: list[str] = []
    for entry in objects if isinstance(objects, list) else []:
        if not isinstance(entry, dict) or entry.get("notes_of") is not None:
            continue
        name, fields = entry.get("name"), entry.get("fields")
        if isinstance(name, str) and isinstance(fields, list) and any(
                isinstance(f, dict) and f.get("type") == "text" and f.get("many") is not True
                for f in fields) and _reads_declared(manifest, name):
            found.append(name)
    return found[:MAX_OBJECTS]


def _names(manifest: Any, default: bool = False) -> list[str]:
    """The objects of *manifest* that one search reads: the names of
    :func:`search_objects`. With *default*, an app that says nothing gives
    :func:`_default_objects`."""
    return search_objects(manifest)[:MAX_OBJECTS] or (
        _default_objects(manifest) if default else [])


def _flat(value: Any) -> str:
    return _SPACE.sub(" ", str(value or "")).strip()


def _reads_declared(manifest: Any, object_name: str) -> bool:
    """True when *manifest* declares a read action on *object_name*:
    ``object:<name>.list`` or ``.get``. The door refuses a read with none
    (``not_declared``). It uses the one grammar, ``parse_uses``."""
    actions = manifest.get("actions") if isinstance(manifest, dict) else None
    if not isinstance(actions, list):
        return False
    for entry in actions:
        ref = parse_uses(entry.get("uses")) if isinstance(entry, dict) else None
        if ref is not None and ref.source == "object" and ref.object == object_name \
                and ref.op in ("list", "get"):
            return True
    return False


def _share(packages: list[Any], apps: list[Any], places: int) -> list[tuple[Any, bool]]:
    """At most *places* of the owned *packages* and the installed *apps*, as
    ``(package, is_viewer)``. Installs keep up to :data:`INSTALLED_SHARE` places,
    and at most half of a smaller number."""
    kept = min(len(apps), INSTALLED_SHARE, places // 2)
    take_owned = min(len(packages), places - kept)
    return [(p, False) for p in packages[:take_owned]] + [
        (a, True) for a in apps[:places - take_owned]]


async def _candidates(db: Any, member: str, org: str | None,
                      default: bool = False,
                      names: Callable[[Any], Any] | None = None) -> list[tuple[Any, bool]]:
    """The packages that *member* reads, as ``(package, is_viewer)``, at most
    :data:`MAX_PACKAGES`. The owner wins over an install of the same app, as
    in the door. BRAIN-6: with *default*, an app that says nothing takes only a
    place that no app with a ``shell.search`` list takes, and it comes after them.
    BRAIN-10c: *names* gives the objects of a manifest in place of :func:`_names`, so an
    app with no search by meaning takes no place in that search. An archived app of the
    member takes none there either, because the sweep drops its vectors."""
    from gateway.package_host.flags import package_host_allowed
    from gateway.package_host.viewer import InstalledApp

    # The one gate of the door. Lazy: the route module imports this one.
    from gateway.routes.studio.invoke import connected_apps

    listed = names or _names
    # BRAIN-1: the one merge of the owned apps and the installs.
    packages, apps = await app_index.live_apps(db, member, host=package_host_allowed(org))
    if names is not None:
        packages = [p for p in packages if p.status != "archived"]
    opened = await connected_apps(db, member, org, [
        a for a in (*packages, *apps)
        if listed(a.manifest) or (default and _default_objects(a.manifest))])
    packages = [a for a in opened if not isinstance(a, InstalledApp)]
    apps = [a for a in opened if isinstance(a, InstalledApp)]
    named = _share([p for p in packages if listed(p.manifest)],
                   [a for a in apps if listed(a.manifest)], MAX_PACKAGES)
    if not default:
        return named
    return named + _share([p for p in packages if _default_objects(p.manifest)],
                          [a for a in apps if _default_objects(a.manifest)],
                          MAX_PACKAGES - len(named))


async def _open_object(db: Any, package: Any, is_viewer: bool, name: str, *,
                       fault: Callable[[Exception], None] | None = None) -> Any | None:
    """The object *name* of one package, or None when the door gives the member no read
    of it. A viewer of an install gets the fields of the installed version only.
    BRAIN-10e: *fault* takes the error of a read that failed."""
    if is_viewer and (name not in package.object_names
                      or not _reads_declared(package.manifest, name)):
        return None
    try:
        async with db.begin_nested():
            obj = await objects_store.get_object_by_name(db, name, package_id=package.id)
    except Exception as exc:  # skip the object, keep the hits
        _stop_if_cancelled(exc)
        _log.warning("studio.search.object_failed", error=type(exc).__name__)
        if fault is not None:
            fault(exc)
        return None
    return package.project(obj) if is_viewer and obj is not None else obj


def _text_fields(obj: Any) -> list[Any]:
    """The fields that give the title and the snippet of a record of *obj*."""
    return [f for f in obj.fields if f.type in TEXT_TYPES and not f.many][:MAX_FIELDS]


def _found(package: Any, obj: Any, rec: Any, keys: list[str], *, org: str | None,
           is_viewer: bool) -> Found:
    """The hit of *rec*: the first text of the fields *keys* is the title, and the others
    are the snippet. Each search builds its hits here, so each hit carries the rules of its app
    (task 6984). *org* and *is_viewer* have no default, so a new search cannot leave them out."""
    parts = [p for p in (_flat(rec.data.get(k)) for k in keys) if p]
    return Found(
        package_id=str(package.id), package_name=str(getattr(package, "name", "") or ""),
        object_name=obj.name, record_id=str(rec.id), title=parts[0] if parts else "",
        snippet=" · ".join(parts[1:]) if len(parts) > 1 else "", updated_at=rec.updated_at,
        rules=chat_rules(org, package.manifest), other_member=is_viewer)


async def _read_package(db: Any, package: Any, is_viewer: bool, who: Viewer,
                        words: str, room: int, deadline: float,
                        default: bool = False, *, org: str | None) -> list[Found]:
    """Up to *room* records of the searched objects of one package
    (:func:`_names` with *default*). Each
    statement runs in a SAVEPOINT with the time left as its deadline. An error
    of one statement skips it, and the records found so far stay."""
    found: dict[tuple[str, str], Found] = {}
    for object_name in _names(package.manifest, default):
        if len(found) >= room or deadline - time.monotonic() <= 0:
            break
        obj = await _open_object(db, package, is_viewer, object_name)
        if obj is None:
            continue
        fields = _text_fields(obj)
        for field in fields:
            left = deadline - time.monotonic()
            if len(found) >= room or left <= 0:
                break
            try:
                # Advisory (R7): the store wraps each statement in its own SAVEPOINT
                # (``_time_limit``). This outer one covers only the timeout setup and
                # its restore. No test fails when it goes, so it is not a fence.
                async with db.begin_nested():
                    page = await objects_store.query_records(
                        db, package_id=package.id, object_id=obj.id, viewer=who,
                        filter=[{"field": field.key, "op": "contains", "value": words}],
                        limit=room, budget_s=left)
            except Exception as exc:  # a timeout, a refusal or a database error
                _stop_if_cancelled(exc)
                code = getattr(exc, "code", None)
                _log.warning("studio.search.read_failed", error=type(exc).__name__,
                             timeout=code == QUERY_TIMEOUT)
                continue
            if page is None:
                continue
            for rec in page.records:
                if is_viewer:
                    rec = package.project_record(obj.name, rec)
                key = (obj.name, rec.id)
                if key in found or len(found) >= room:
                    continue
                found[key] = _found(package, obj, rec, [f.key for f in fields], org=org,
                                    is_viewer=is_viewer)
    return list(found.values())


def _stop_if_cancelled(exc: BaseException) -> None:
    """Re-raise a cancel that another error replaced.

    A task that is cancelled in the middle of a statement can see its
    ``CancelledError`` replaced by a ``PendingRollbackError`` from the
    ``finally`` of the store. ``Task.cancelling()`` still says the task was
    asked to stop, so the search stops too, and the cancel is not swallowed."""
    task = asyncio.current_task()
    if task is not None and task.cancelling():
        raise asyncio.CancelledError() from exc


async def search_records(user: Any, q: str, k: int, *,
                         budget_s: float | None = None) -> list[Found]:
    """The records that match *q* in the searched objects of the packages that
    *user* reads. Flag off, no member or no words: no read at all. *budget_s* is
    the time until the caller cancels the search."""
    from gateway.package_host.viewer import row_viewer
    from gateway.routes.studio.flags import (
        search_allowed,
        search_default_allowed,
        studio_allowed,
    )

    org = getattr(user, "organization_id", None)
    member = str(getattr(user, "email", "") or "").strip().lower()
    words = _flat(q)
    total = max(0, min(int(k), MAX_TOTAL))
    if not (studio_allowed(org) and search_allowed(org)) or "@" not in member \
            or not words or not total:
        return []
    deadline = time.monotonic() + (
        BUDGET_S if budget_s is None else min(BUDGET_S, budget_s * BUDGET_SHARE))
    default = search_default_allowed(org)
    hits: list[Found] = []
    async with _tenant_session() as db:
        try:
            async with db.begin_nested():
                candidates = await _candidates(db, member, org, default)
        except Exception as exc:
            _stop_if_cancelled(exc)
            _log.warning("studio.search.candidates_failed", error=type(exc).__name__)
            return []
        for package, is_viewer in candidates:
            room = min(PER_PACKAGE, total - len(hits))
            if room <= 0 or deadline - time.monotonic() <= 0:
                break
            try:
                # SHARE-1a: the roles of a member belong to one install.
                hits += await _read_package(db, package, is_viewer,
                                            row_viewer(member, package, org,
                                                       surface=SURFACE_SEARCH), words, room,
                                            deadline, default, org=org)
            except Exception as exc:  # one package never fails the search
                _stop_if_cancelled(exc)
                _log.warning("studio.search.package_failed", package=str(package.id),
                             error=type(exc).__name__)
                continue
    return hits[:total]
