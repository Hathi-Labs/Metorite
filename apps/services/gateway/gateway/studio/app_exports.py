"""BRAIN-9a: one Studio app reads the records that another Studio app exports.

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-9.md``. An action of app B
declares ``app:<package uuid>.<object>.list`` or ``.get``. App A declares
``exports`` in its manifest. This module holds the A side of that read, and the
action door (``routes/studio/invoke.py``) is its one caller for a record.

**The rules.**

* The read runs as the calling member, from the session. The owner of A reads
  the PUBLISHED version, and never the draft. Each other member reads the
  version of A that is installed for them. That version names the export.
* The viewer of A comes from the install of A (``viewer.row_viewer``). A role
  of B never gives a right in A.
* Each miss is one None: another org, no install, a paused, an archived or a
  draft app, no export, or an object that is not exported. The door answers one
  404, and it logs no reason.
* A filter and a sort take only an exported field that the member may read.
  Each other key gets the refusal of a key that does not exist.
* A field that is ``personal`` or ``restricted`` NOW is not exported, also when the
  version of the member exports it (SHARE-2a, :func:`_levels_now`). It holds for the
  owner of A too, because the app B is the reader.
* A field that the store holds NOW as a relation or a file, or with ``lines``, is not
  exported (BRAIN-9b, :func:`_normal`). The manifest of the member has the same rule.
* An answer holds the record id and the exported fields. It holds no writer, no
  name of a related record and no time.

Flag: ``STUDIO_APP_EXPORTS_ORGS`` (``routes/studio/flags.app_exports_allowed``).
Fence: ``tests/unit/test_studio_exports_r8.py``.
"""

from __future__ import annotations

import asyncio
import dataclasses
import re
import unicodedata
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from acb_common import studio_query
from acb_common.studio_access import SURFACE_EXPORT, AccessChanged, Viewer
from acb_common.studio_fields import NORMAL, RESTRICTED, FieldSpec
from acb_common.studio_manifest import (
    EXPORT_OPS,
    EXPORT_REFUSED_TYPES,
    exported_fields,
)
from acb_common.studio_rules import stored_rules
from acb_common.studio_sensitivity import LevelObject, install_levels, package_levels, raw_levels

from gateway.package_host import resolve
from gateway.package_host import viewer as _viewer
from gateway.package_host.flags import package_host_allowed
from gateway.studio import app_index, objects_store
from gateway.studio.packages_store import CopyTerms
from gateway.studio.reach import live_package, reach_package

__all__ = ["Export", "app_names", "check_list", "export_rows", "get", "list_page", "newly_open",
           "reach"]

#: The words of a catalog row whose app has no name that may show.
OTHER_APP = "another app"


@dataclasses.dataclass(frozen=True)
class Export:
    """One export that a member reaches now: the app A, its object, the fields
    that the version of the member exports and that hold no level now, and the
    viewer of A."""

    package_id: str
    #: The version of A that the member reads.
    version: int
    object: str
    fields: frozenset[str]
    viewer: Viewer
    manifest: Mapping[str, Any]
    #: The installed app, or None for the owner of A.
    install: _viewer.InstalledApp | None


async def reach(db: Any, *, member: str, org: str, package_id: str,
                object_name: str) -> Export | None:
    """The export *object_name* of the app *package_id* as *member* reads it
    now, or None for each miss.

    *db* is the tenant session of the door. *member* and *org* come from the
    session, never from request input (R5)."""
    found = await reach_package(db, member, org, package_id)
    if found is None or found.paused:
        return None
    install = found.app
    if found.owned is not None:
        if found.owned.status == "archived":
            return None
        live = await live_package(db, found.owned)
        if live is None or live.live_version is None:
            return None
        manifest, version = live.manifest, int(live.live_version)
    else:
        assert install is not None
        manifest, version = install.manifest, install.version
    if not _names(manifest):
        return None
    stored = await objects_store.list_objects(db, package_id)
    fields = (await asyncio.to_thread(_open_now, manifest, stored, [object_name])).get(object_name)
    if not fields:
        return None
    # The roles of A only, from the install of A. The app that asks gives none.
    # SHARE-2c: the answer goes to another app, so it takes the strictest surface.
    viewer = (Viewer(member, surface=SURFACE_EXPORT) if install is None
              else _viewer.row_viewer(member, install, org, surface=SURFACE_EXPORT))
    return Export(package_id=package_id, version=version, object=object_name, fields=fields,
                  viewer=viewer, manifest=manifest, install=install)


def _names(manifest: Mapping[str, Any]) -> list[str]:
    """The objects that the entries of ``exports`` name, once each."""
    entries = manifest.get("exports")
    return list(dict.fromkeys(e["object"] for e in (entries if isinstance(entries, list) else ())
                              if isinstance(e, Mapping) and isinstance(e.get("object"), str)))


#: What a version gives other apps: the fields of each object.
_Given = dict[str, frozenset[str]]


def _gives(manifest: Mapping[str, Any] | None, levels: Mapping[str, Mapping[str, str]] | None = None) -> _Given:
    """The fields of each object that the exports of *manifest* give. *levels* is ``raw_levels`` of it by default."""
    names = _names(manifest) if manifest else []
    said = (raw_levels(manifest) if levels is None else levels) if names else {}
    return {n: f for n in names if (f := exported_fields(manifest, n, said))}


def _install_gives(live: Mapping[str, Any] | None, installed: Any, stored: frozenset[tuple[str, str]]) -> _Given:
    """Task 6942. What an install of the version *installed* gives other apps while *live* is live, as the door
    decides it (:func:`_open_now` and the view of the store). The door asks the installed version, and then the
    tables, the levels and the rules of now (``install_levels``). *stored* is each field with a level in the
    store. A manifest that is no document gives nothing."""
    own = _gives(installed) if isinstance(installed, Mapping) else {}
    if not own or live is None:
        return {}
    held: dict[str, dict[str, str]] = {}
    for name, key in stored:
        held.setdefault(name, {})[key] = RESTRICTED
    now = _gives({**live, "exports": installed.get("exports")}, install_levels(live, installed, held))
    return {n: f & now[n] for n, f in own.items() if n in now}


def newly_open(live: Mapping[str, Any] | None, installed: Sequence[Any], after: Mapping[str, Any],
               history: CopyTerms, was: CopyTerms | None = None) -> dict[str, list[list[str]]]:
    """BRAIN-9d and BRAIN-9f. What *after* opens to other apps, in the shape of an answer. A publish
    and a restore both answer it, and a key with no row is absent.

    ``exported``: each object and field that other apps can read, and could not with *live* or
    with one of *installed*. *live* is the live version, and None is "no version". *installed* is the raw
    manifest of each install that moves to *after*, and :func:`_install_gives` reads it as the door does.
    ``copied``: the same for a copy, by the rule of the door
    (``CopyTerms.allows``). *history* is ``packages_store.copy_history`` without *after*. *was* is the
    same, read before the sync of *after* changed a level, and it judges the old versions. None is *history*.

    ``copy_blocked`` (BRAIN-9e): each field that stops a copy of a marked entry of *after*, as
    ``[object, field, cause, effect]``. The cause is that of ``CopyTerms.blocks``. The effect is
    ``stops`` when the live version allowed the copy, and else ``waits``. The version of an install
    alone opens no copy (``viewer.copy_rule``), so it does not count here.

    Pure. ⚠️ Run it in a thread, as :func:`_open_now`."""
    was = history if was is None else was
    olds = [((live or {}).get("exports"), _gives(live)), *(
        (m.get("exports") if isinstance(m, Mapping) else None, _install_gives(live, m, was.levels))
        for m in installed)]
    own = raw_levels(after) if _names(after) else {}
    new = after.get("exports"), _gives(after, own)
    # The store gets the levels of a prepared version at the press only.
    now = dataclasses.replace(
        history, every=(*history.every, after.get("exports")),
        levels=history.levels | {(o, k) for o, held in own.items() for k, level in held.items() if level != NORMAL})

    def given(version: tuple[Any, _Given], copies: CopyTerms | None) -> set[tuple[str, str]]:
        exports, fields = version
        return {(n, k) for n, keys in fields.items() if copies is None or copies.allows(exports, n) for k in keys}

    def opened(old: CopyTerms | None, copies: CopyTerms | None) -> list[list[str]]:
        held = set.intersection(*(given(v, old) for v in olds))
        return [list(row) for row in sorted(given(new, copies) - held)]

    def effect(name: str) -> str:
        return "stops" if live and was.allows(live.get("exports"), name) else "waits"

    blocked = [[name, key, cause, effect(name)] for name in sorted(_names(after))
               for key, cause in (now.blocks(after.get("exports"), name) or {}).items()]
    said = {"exported": opened(None, None), "copied": opened(was, now), "copy_blocked": blocked}
    return {key: rows for key, rows in said.items() if rows}


def _open_now(manifest: Mapping[str, Any], stored: Sequence[objects_store.StudioObject],
              names: Sequence[str]) -> dict[str, frozenset[str]]:
    """The fields that *manifest* exports of each object of *names* and that the store
    still opens (:func:`_normal`). An object with none is absent. *stored* is the objects
    of the same app.

    Pure. ⚠️ Run it in a thread: an app at the caps costs more than 50 ms. The levels of
    the manifest and of the store are each computed once for all *names*."""
    said = raw_levels(manifest)
    given = {n: f for n in names if (f := exported_fields(manifest, n, said)) is not None}
    levels = _levels_now(stored, manifest) if given else {}
    held = {o.name: o.fields for o in stored}
    return {n: left for n, f in given.items()
            if (left := _normal(f, levels.get(n, {}), held.get(n, ())))}


def _levels_now(stored: Sequence[objects_store.StudioObject],
                manifest: Mapping[str, Any]) -> dict[str, dict[str, str]]:
    """The level of each field of *stored*, the objects of an app now. A publish raises a
    level after a member installed an older version, and that version says nothing of
    it. The rules of *manifest*, the version of the member, count too: a field that
    this version computes can still hold values of a rule that a later one dropped."""
    objects = manifest.get("objects")
    was = {o["name"]: stored_rules(o.get("rules") or [])
           for o in (objects if isinstance(objects, list) else ())
           if isinstance(o, Mapping) and isinstance(o.get("name"), str)}
    return package_levels([
        LevelObject(o.name, o.fields, o.constraints, o.access, was=was.get(o.name, ()))
        for o in stored])


def _normal(fields: frozenset[str], levels: Mapping[str, str],
            held: Sequence[FieldSpec]) -> frozenset[str]:
    """*fields* that the store opens now. *levels* and *held* are the levels and the
    fields of the stored object. A field that holds a level leaves, and so does a field
    that the store does not hold (fail closed). BRAIN-9b: a field whose stored type is
    in :data:`EXPORT_REFUSED_TYPES`, or that holds ``lines``, leaves too. The manifest
    of an older version can still name its old type."""
    refused = {f.key for f in held if f.type in EXPORT_REFUSED_TYPES or f.lines is not None}
    return frozenset(k for k in fields - refused if levels.get(k, RESTRICTED) == NORMAL)


def _shown(export: Export, record: objects_store.Record) -> dict[str, Any]:
    """The answer for one record: its id and the exported fields that it holds."""
    return {"id": record.id,
            "data": {k: v for k, v in record.data.items() if k in export.fields}}


async def _object(db: Any, export: Export) -> objects_store.StudioObject | None:
    try:
        return await objects_store.get_object_by_name(
            db, export.object, package_id=export.package_id)
    except objects_store.ObjectStoreError:
        return None


async def get(db: Any, export: Export, record_id: str) -> dict[str, Any] | None:
    """The exported fields of one record, or None. A record that the row rules
    of A hide from the member is None, as a record that does not exist is."""
    try:
        obj = await _object(db, export)
        rec = None if obj is None else await objects_store.get_record(
            db, obj.id, str(uuid.UUID(record_id)), package_id=export.package_id,
            viewer=export.viewer)
    except (AccessChanged, objects_store.ObjectStoreError, ValueError):
        # The newest publish of A gives other rights than the installed version.
        return None
    return None if rec is None else _shown(export, rec)


async def list_page(db: Any, export: Export, body: Mapping[str, Any]) -> dict[str, Any] | None:
    """One page of the exported records, or None for a miss.

    *body* holds ``filter``, ``sort``, ``limit`` and ``offset``. The counts are
    those of the rows that the member may read (``query_records``). Raises
    :class:`~acb_common.studio_query.QueryError` for a refused query."""
    try:
        obj = await _object(db, export)
        if obj is None:
            return None
        hidden = await objects_store.query_hidden_keys(
            db, package_id=export.package_id, object_id=obj.id, viewer=export.viewer)
        if hidden is None:
            return None
        # ⚠️ Without this check, the caller finds the value of a hidden field with
        # one filter after the other. The refusal is that of an unknown key.
        open_fields = tuple(f for f in obj.fields if f.key in export.fields - hidden)
        studio_query.parse_query(open_fields, body.get("filter"), body.get("sort"))
        page = await objects_store.query_records(
            db, package_id=export.package_id, object_id=obj.id, viewer=export.viewer,
            filter=body.get("filter"), sort=body.get("sort"), limit=body.get("limit"),
            offset=body.get("offset"))
    except (AccessChanged, objects_store.ObjectStoreError):
        return None
    if page is None:
        return None
    return {"records": [_shown(export, r) for r in page.records], "total": page.total,
            "total_at_least": page.total_at_least, "offset": page.offset,
            "limit": page.limit, "line": page.line}


def check_list(body: Mapping[str, Any]) -> None:
    """The part of the query check that needs no app. The door runs it before it
    reaches A, so a bad shape gets one answer for an app that exists and for one
    that does not. Raises ``QueryError``."""
    studio_query.check_shape(body.get("filter"), body.get("sort"))
    studio_query.page_bounds(body.get("offset"), body.get("limit"))


def _rows_of(app: _viewer.InstalledApp, stored: Sequence[objects_store.StudioObject], *,
             owned: bool) -> list[dict[str, Any]]:
    """The catalog rows of one app: a list and a get of each object that it exports
    now, by the rule of :func:`reach`. *stored* is the objects of this app. Pure."""
    given = _open_now(app.manifest, stored, _names(app.manifest))
    if not given:
        return []
    row = app_index.index_row(app, owned=owned)
    shown = OTHER_APP if row is None else row.name
    return [{
        "id": f"app:{app.id}.{name}.{op}", "title": f"{op.capitalize()} {name} of {shown}",
        "source": "app_export", "class": "A", "input_schema": None, "output_schema": None,
        "connection": None, "app": app.id, "tool": None,
        # SHARE-1c-5: True when the member does not own the app. A reader takes a missing key as True.
        "other_member": not owned,
    } for name in given for op in EXPORT_OPS]


async def export_rows(db: Any, *, member: str, org: str | None) -> list[dict[str, Any]]:
    """The exports that *member* can read now, as rows of the action catalog: the
    published version of each own app, and the version of each app that is
    installed for the member. The caller asks the flag."""
    owned, seen = await app_index.live_apps(db, member, host=package_host_allowed(org))
    own = [_viewer.version_app(str(p.id), p.live_version, p.manifest)
           for p in owned if p.status != "archived"]
    asked = [(app, mine) for app, mine in (*((a, True) for a in own), *((a, False) for a in seen))
             if app is not None and _names(app.manifest)]
    if not asked:
        return []
    # Two statements for all the apps. An app with no stored object exports nothing.
    stored = await objects_store.list_objects_of(db, {app.id for app, _mine in asked})
    return await asyncio.to_thread(lambda: [
        r for app, mine in asked for r in _rows_of(app, stored.get(app.id, []), owned=mine)])


async def app_names(db: Any, *, member: str, org: str | None,
                    ids: frozenset[str]) -> dict[str, dict[str, str]]:
    """The name and the owner of each app of *ids* that *member* can open, for
    an install card. An app that the member cannot open is not in the answer, so
    the card says "another app" and does not say that the app exists.

    The name of an app comes from its author, so the owner always goes with it, and the
    name holds no quote and no bracket (task 6835)."""
    if not ids:
        return {}
    out: dict[str, dict[str, str]] = {}
    host = package_host_allowed(org)
    installs = await resolve.visible_installs(db, viewer=member) if host else []
    owners = {i.app_id: str(i.owner_email or "") for i in installs}
    owned, seen = await app_index.live_apps(db, member, host=host, installs=installs)
    for pkg in owned:
        name = _plain(pkg.manifest)
        if str(pkg.id) in ids and name:
            out[str(pkg.id)] = {"name": name, "owner": str(pkg.owner_email)}
    for app in seen:
        name = _plain(app.manifest)
        if app.id in ids and name and owners.get(app.id):
            out[app.id] = {"name": name, "owner": owners[app.id]}
    return out


#: The quote signs that Unicode does not class as an opening or closing sign: the double
#: ones, the primes, the accents that stand alone and the quote ornaments.
_QUOTE_SIGNS = frozenset(
    "\"`\u00b4\u02b9\u02ba\u02ca\u02cb\u02dd\u02ee\u02f5\u02f6\u05f3\u05f4"
    "\u2032\u2033\u2034\u2035\u2036\u2037\u2057\u275b\u275c\u275d\u275e\u275f\u2760"
    "\u3003\uff02\uff40\U0001f676\U0001f677\U0001f678")
#: Each sign that a person writes for an apostrophe.
_APOSTROPHES = str.maketrans(dict.fromkeys("\u2018\u2019\u02bc\uff07", "'"))
#: An apostrophe that does not stand between two letters or digits. Two in a row look like
#: a closing quote.
_LOOSE_APOSTROPHE = re.compile(r"(?<!\w)'|'(?!\w)")


def _plain(manifest: Mapping[str, Any]) -> str:
    """The name of the version, or nothing when it holds a hidden character. A card shows
    the name in quotes. So each quote and each bracket goes, because the name could seem to
    end at one, with false words after it (task 6835). An apostrophe inside a word stays."""
    from acb_skills import skill_packs

    found = manifest.get("name")
    try:
        skill_packs.check_viewer_name(found if isinstance(found, str) else "")
    except ValueError:
        return ""
    text = found if isinstance(found, str) else ""
    text = "".join(c for c in text.translate(_APOSTROPHES) if c not in _QUOTE_SIGNS
                   and unicodedata.category(c) not in ("Pi", "Pf", "Ps", "Pe"))
    return _LOOSE_APOSTROPHE.sub("", text).strip()
