"""The read of an installed Studio app by a member who does not own it
(WS-STU J2a, ``ai_studio.md`` §14 J2a).

The owner reads a package through ``studio/packages_store.get_package``, and
that path does not change. Each other member reads an app only through an
install that the member sees. This module is that read. Its callers are
``GET /studio/packages/{id}`` (``routes/studio/packages.py``) and the one
check of the action door (``routes/studio/invoke.py::_check``). Each caller
reads the owner first, and calls this module only after the owner read
misses and while ``PACKAGE_HOST_ORGS`` holds the org.

**One rule of who sees an install.** :func:`installed_app` calls
:func:`gateway.package_host.resolve.visible_installs`, the read that the
sidebar uses (``INSTALLS_SQL`` and ``widest_per_app``). So a member reads an
app here exactly when the sidebar shows its install to that member. The
module holds no SQL and runs no second query of the installs.

**The installed version, never the draft.** The answer holds the manifest of
the version that the install runs. An install with no version (a draft) gives
None, so a draft never reaches a member who does not own it. A paused, an
archived and an expired install, and an archived or a paused app (J3a), give
None, because the resolve shows none of them. When the member sees the app at two scopes, the
widest install wins (``widest_per_app``), as in the sidebar.

**The fields of the installed version (J2a fix round 1).** A publish only adds
fields to the object rows, so the rows can hold a field that a newer version
added. :meth:`InstalledApp.project` keeps the fields and the rules that the
installed version declares, and :meth:`InstalledApp.project_record` keeps
only their values. A record that a viewer reads names no member who wrote
it.

**Records and roles (C8a, SHARE-1a).** The row rules and the hidden keys of
C8a bind each read of a viewer, in the store. :func:`row_viewer` is the ONE
place that gives a member the roles of an install. While
``STUDIO_APP_ROLES_ORGS`` holds the org, its answer carries the roles that the
role map of the install gives the member, and the installed access of each
object. The store then compares that access with the newest publish and stops
on a difference. With the flag off, a member who does not own the app has no
role, as before SHARE-1a. :func:`may_write` says if those roles write an
object at all. The action door asks it, and the store decides each record.

**What the screen may draw (SHARE-1f, task 6600).** :func:`can_do` gives the
verbs of the member for each object. It is an answer only: no route takes it
from a body, and no table stores it. It holds no address, no group and no role.
It asks the same helpers as the door: :func:`row_viewer`, :func:`may_save` and
``objects_store.object_scope``. Fence: ``test_r8_can_equals_what_the_door_allows``.

**Tenancy (R5).** The caller opens the session with ``tenant_session()``,
and the viewer is ``user.email``, never request input. The read folds the
address to lower case. A viewer with no ``@`` reads nothing.

**The skill of an install for the chat (WS-STU F10b-3).** :func:`app_skills`
gives the skill of the installed version of each app that a member sees and
does not own, for ``orchestrator._tool_injection``. It reads through
:func:`gateway.package_host.resolve.visible_installs` too, so it keeps the
widest install of each app. It keeps only an approved org install
(``resolve.org_install_approved``), skips the owner (``resolve.owns``) and an
install with no version, and caps the list at ``MAX_APP_SKILLS``.

Fences: ``tests/unit/test_studio_package_viewer.py`` (no database) and
``tests/unit/test_studio_package_viewer_r8.py`` (a real database, two orgs).
F10b-3: ``tests/unit/test_package_skill_packs_r8.py``.

**The rights of the member for the chat (SHARE-1c-2b).** :func:`chat_rights` gives
the ``can`` of one such app, by the function of the package route
(:func:`rights_of`).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from acb_common import get_logger
from acb_common.db import current_tenant
from acb_common.studio_access import (
    EDITOR,
    AccessChanged,
    Grant,
    Scope,
    Viewer,
    stored_access,
)
from acb_common.studio_flags import app_exports_on, app_roles_on, connection_reads_on
from acb_common.studio_manifest import OutsideReads, manifest_hash, outside_reads, parse_uses
from acb_common.studio_rules import ROLLUP, ConstraintError, Rule, parse_rules, stored_rules

from gateway.package_host import resolve
from gateway.studio.objects_store import (
    Record,
    StudioObject,
    create_never_saves,
    list_objects,
    object_scope,
    source_scopes,
    unread_keys,
)
from gateway.studio.packages_store import (
    MAX_APP_SKILLS,
    AppSkill,
    CopyTerms,
    copy_terms,
    ever_reads,
)

_log = get_logger(__name__)

#: The access of a member who reads an app through an install.
VIEWER = "viewer"

#: SHARE-1f. The verbs that :func:`can_do` names, in the order of its answer.
READ_VERBS = ("list", "get")
WRITE_VERBS = ("create", "update", "delete")


@dataclass(frozen=True)
class InstalledApp:
    """One Studio app as a member who does not own it reads it: the app id,
    the installed version and the manifest of that version."""

    id: str
    version: int
    manifest: dict[str, Any]
    #: WS-STU I9a. The scope of the install and the review status of its
    #: version. The action door reads them for an ``org`` connection need.
    scope_kind: str | None = None
    review_status: str | None = None
    #: SHARE-1a. The roles that the role map of this install gives the member.
    #: Only :func:`row_viewer` turns them into rights, behind the flag.
    roles: frozenset[str] = frozenset()

    @property
    def declared_roles(self) -> frozenset[str]:
        """The role names that the installed version declares."""
        found = self.manifest.get("roles")
        return frozenset(r for r in found if isinstance(r, str)) if isinstance(
            found, list) else frozenset()

    def access_of(self) -> dict[str, tuple[Grant, ...] | None]:
        """SHARE-1a. The parsed grants of each object of the installed version,
        by name, and None for an open object. A list that does not read closes
        its object (``stored_access``)."""
        return {name: stored_access(entry.get("access"))
                for name, entry in self._objects().items()}

    @property
    def name(self) -> str:
        """The name of the installed version, or an empty text."""
        found = self.manifest.get("name")
        return found if isinstance(found, str) else ""

    @property
    def description(self) -> str:
        """The purpose of the installed version, or an empty text."""
        found = self.manifest.get("purpose")
        return found if isinstance(found, str) else ""

    @property
    def object_names(self) -> frozenset[str]:
        """The names of the objects that the installed version declares."""
        return frozenset(self._objects())

    def _objects(self) -> dict[str, Mapping[str, Any]]:
        """Each object entry of the installed manifest, by its name."""
        found = self.manifest.get("objects")
        if not isinstance(found, list):
            return {}
        return {o["name"]: o for o in found
                if isinstance(o, Mapping) and isinstance(o.get("name"), str)}

    def field_keys(self, object_name: str) -> frozenset[str]:
        """The keys of the fields that the installed version declares for
        *object_name*. An object that the version does not declare has none."""
        entry = self._objects().get(object_name)
        fields = entry.get("fields") if entry is not None else None
        if not isinstance(fields, list):
            return frozenset()
        return frozenset(f["key"] for f in fields
                         if isinstance(f, Mapping) and isinstance(f.get("key"), str))

    def field_types(self, object_name: str) -> dict[str, str]:
        """The type of each field that the installed version declares for
        *object_name*, by key. A viewer takes the type from here, never from
        the draft row, so a draft that retypes a field changes nothing."""
        entry = self._objects().get(object_name)
        fields = entry.get("fields") if entry is not None else None
        if not isinstance(fields, list):
            return {}
        return {f["key"]: str(f.get("type")) for f in fields
                if isinstance(f, Mapping) and isinstance(f.get("key"), str)}

    def _rules(self, object_name: str) -> tuple[Rule, ...]:
        """The rules that the installed version declares for *object_name*,
        read as a publish reads them. A list that the authoring check refuses
        now is read with the store reader, which never fails."""
        entry = self._objects().get(object_name)
        raw = (entry.get("rules") if entry is not None else None) or []
        try:
            return parse_rules(raw)
        except ConstraintError:
            return stored_rules(raw)

    def rules_of(self, object_name: str) -> tuple[Rule, ...]:
        """The rules of *object_name* in the installed version, as
        :meth:`project` gives them, for a caller with no object row (BRAIN-11)."""
        return self._rules(object_name)

    def project(self, obj: StudioObject) -> StudioObject:
        """The object row *obj* as the installed version declares it.

        A publish only adds a field, so the rows can hold a field of a newer
        version. A viewer sees only the fields of the installed version, and
        its rules. A publish may give a field a new label, more options or no
        ``required`` in place (``objects_store.safe_edit``, STU-MCP S3h). The label is
        the one of the installed version (:meth:`relabel`). The options and
        ``required`` are those of the store, because a record of now can hold a new
        option or no value."""
        keys = self.field_keys(obj.name)
        shown = self.relabel(obj)
        return replace(shown, fields=tuple(f for f in shown.fields if f.key in keys),
                       constraints=self._rules(obj.name))

    def relabel(self, obj: StudioObject) -> StudioObject:
        """The object row *obj* with the field labels of the installed version, which
        its members agreed to (STU-MCP S3h). A field that the version does not
        declare keeps the stored label."""
        entry = self._objects().get(obj.name)
        fields = entry.get("fields") if entry is not None else None
        labels = {f["key"]: f.get("label") for f in (fields if isinstance(fields, list) else [])
                  if isinstance(f, Mapping) and isinstance(f.get("key"), str)}
        return replace(obj, fields=tuple(
            replace(f, label=labels[f.key]) if f.key in labels and f.label != labels[f.key] else f
            for f in obj.fields))

    def project_record(self, object_name: str, record: Record) -> Record:
        """The record *record* as a viewer reads it: only the values of the
        fields that the installed version declares, and no address of the
        member who wrote it.

        D22b-1 (owner answer 744a80e5): the ``author`` field of a notes object
        is a declared field, so its value stays. It is the one address that a
        viewer reads, and only because the manifest declares it. The columns
        ``created_by`` and ``updated_by`` stay blank."""
        keys = self.field_keys(object_name)
        return replace(record, data={k: v for k, v in record.data.items() if k in keys},
                       created_by="", updated_by="")


def _manifest(raw: Any) -> dict[str, Any] | None:
    """The manifest of an install row as a dict, or None (fail closed)."""
    if isinstance(raw, str | bytes):
        try:
            raw = json.loads(raw)
        except ValueError:
            return None
    return dict(raw) if isinstance(raw, Mapping) else None


def installed(rows: list[resolve.InstallRow], app_id: str) -> InstalledApp | None:
    """The app *app_id* among the installs *rows* that a member sees, or None.

    Pure. *rows* come from ``resolve.visible_installs``, one for each app. A
    draft (no version) and a manifest that is not a JSON object give None.
    """
    for row in rows:
        if row.app_id != app_id:
            continue
        manifest = _manifest(row.manifest)
        if row.version is None or manifest is None:
            return None
        return InstalledApp(id=row.app_id, version=row.version, manifest=manifest,
                            scope_kind=row.scope_kind, review_status=row.review_status,
                            roles=row.roles)
    return None


def row_viewer(member: str, app: Any, org: str | None, *, surface: str | None = None) -> Viewer:
    """The viewer of *member* on *app*, for the row rules of the store (C8a).
    SHARE-1a: the one helper that builds a viewer with roles.

    *member* and *org* come from the session, never from request input (R5).
    With *app* an :class:`InstalledApp` and *org* on ``STUDIO_APP_ROLES_ORGS``,
    the viewer carries the roles of the install and the installed access. It
    keeps only the roles that the installed version declares, and
    ``+editor``. So a map that is older than the version gives no unknown role.
    Each other call gives the member with no role and no installed access: the
    owner of a package, a package of the product, and an org off the flag.

    SHARE-2c: *surface* says where the answer goes (``studio_access.SURFACES``).
    Without one, no sensitive value leaves the store."""
    if not isinstance(app, InstalledApp) or not app_roles_on(org):
        return Viewer(member, surface=surface)
    roles = app.roles & (app.declared_roles | {EDITOR})
    return Viewer(member, roles, installed=app.access_of(), surface=surface)


def may_write(viewer: Viewer, object_name: str) -> bool:
    """SHARE-1a. True when the roles of *viewer* write some record of
    *object_name*, by the installed access. Pure. It opens the action door
    only. The store checks the record, the keys and the stored access again. A
    viewer with no installed access writes nothing."""
    if viewer.installed is None or object_name not in viewer.installed:
        return False
    grants = viewer.installed[object_name]
    if grants is None:
        return EDITOR in viewer.roles
    return any(g.write and g.role in viewer.roles - {EDITOR} for g in grants)


async def reads_outside(db: Any, app: InstalledApp) -> OutsideReads:
    """BRAIN-8b. What the installed version of *app*, or any other version of it, reads
    outside the app: CRM records, tasks and exports. A tab can stay open on an old version
    after an upgrade, so each version counts.

    CONN-1: a read of a connected server, or of an "Add API" connection (CONN-3), counts
    too, while ``STUDIO_CONNECTION_READS_ORGS`` holds the bound org. Off, no published app
    reads one, so the answer is that of before."""
    now = outside_reads(app.manifest)
    if not now.core:
        now = now | await ever_reads(db, app.id)
    return _open_reads(now)


def _open_reads(reads: OutsideReads) -> OutsideReads:
    """*reads* with no connection read while the flag of CONN-1 leaves the bound org out."""
    if reads.connections and not connection_reads_on(current_tenant()):
        return replace(reads, connections=False)
    return reads


@dataclass(frozen=True)
class CopyRule:
    """BRAIN-9c. The part of :func:`core_app` that is the same for each member. *closed*
    stops a save of each member who does not own the app. Else *exports* are the reads of
    other apps, and *terms* say what each of those apps allows."""

    closed: bool
    exports: frozenset[tuple[str, str]] = frozenset()
    terms: Mapping[str, CopyTerms] = field(default_factory=dict)


async def copy_rule(db: Any, app: InstalledApp) -> CopyRule:
    """The :class:`CopyRule` of *app*. A core read always closes it, and so does a read of a
    connected server (CONN-1): the owner may not hold the grant of it. A read of an export
    closes it, unless the flag holds the bound org and the live version of the other app
    allows a copy. One statement reads all the other apps."""
    reads = await reads_outside(db, app)
    closed = reads.core or reads.connections
    if closed or not reads.exports:
        return CopyRule(closed=closed)
    if not app_exports_on(current_tenant()):
        return CopyRule(closed=True)
    terms = await copy_terms(db, {package for package, _name in reads.exports})
    if not all(package in terms and terms[package].allows(terms[package].live, name)
               for package, name in reads.exports):
        return CopyRule(closed=True)
    return CopyRule(False, reads.exports, terms)


async def core_app(db: Any, app: InstalledApp, member: str, rule: CopyRule | None = None) -> bool:
    """BRAIN-8b. True when *app* saves nothing for *member*, who does not own it: it reads
    CRM records or tasks, or an export that may not be copied (BRAIN-9c). The ONE source of
    *core* for :func:`may_save`.

    The live version of the other app closes (:func:`copy_rule`). The version of it that
    *member* reads opens: it must allow the copy too, so a mark waits for the approval of
    the install. A member who sees no install follows the live version alone, and so does
    the owner of that app, who reads it (``app_exports.reach``). *member* comes from the
    session. *rule* is the :func:`copy_rule` of *app* for a caller that asks for more than
    one member. The answer is a yes or a no, and it names nothing of the other app."""
    rule = await copy_rule(db, app) if rule is None else rule
    if rule.closed or not rule.exports:
        return rule.closed
    for row in await resolve.visible_installs(db, viewer=member):
        names = [name for package, name in rule.exports if package == row.app_id]
        if not names or resolve.owns(row, member):
            continue
        given = (_manifest(row.manifest) or {}).get("exports")
        if row.version is None or not all(rule.terms[row.app_id].allows(given, n) for n in names):
            return True
    return False


def may_save(viewer: Viewer, object_name: str, core: bool) -> bool:
    """SHARE-1f. :func:`may_write`, less an app that :func:`core_app` closes: the
    door saves nothing for a viewer of such an app (BRAIN-8a, BRAIN-9c). The action
    door (``invoke._check``), the upload and :func:`can_do` ask it, so a new
    condition here binds the three. *core* is the answer of :func:`core_app`. It has
    no default, so no caller can forget it. Pure."""
    return may_write(viewer, object_name) and not core


async def door_saves(db: Any, app: InstalledApp, viewer: Viewer, object_name: str) -> bool:
    """BRAIN-8b. :func:`may_save` for one object, for the action door and the upload.
    It reads the versions, also those of another app, only when the roles write the
    object, so a refused write of a viewer with no such role costs no query."""
    return may_write(viewer, object_name) and may_save(
        viewer, object_name, await core_app(db, app, viewer.email))


def _declared_verbs(app: InstalledApp) -> dict[str, set[str]]:
    """The verbs that the actions of the installed version declare, by object."""
    out: dict[str, set[str]] = {}
    actions = app.manifest.get("actions")
    for entry in actions if isinstance(actions, list) else []:
        ref = parse_uses(entry.get("uses")) if isinstance(entry, Mapping) else None
        if ref is not None and ref.source == "object":
            out.setdefault(str(ref.object), set()).add(str(ref.op))
    return out


def _write_stops(viewer: Viewer, name: str, rows: Sequence[StudioObject]) -> bool:
    """True when a write of *name* stops because the access of a roll-up parent
    changed. The store builds the scope of each such parent too."""
    try:
        for parent in rows:
            if any(r.kind == ROLLUP and r.source == name for r in parent.constraints):
                object_scope(viewer, parent)
    except AccessChanged:
        return True
    return False


def _saves_lines(viewer: Viewer, name: str | None, rows: Sequence[StudioObject], core: bool) -> bool:
    """SHARE-1f-2. True when a save of a parent can write a line of the object *name*
    (C13). The door asks no declared verb for a line, only the roles and the store."""
    child = next((o for o in rows if o.name == name), None)
    try:
        return (child is not None and child.writer is None and may_save(viewer, child.name, core)
                and object_scope(viewer, child).writes and not _write_stops(viewer, child.name, rows))
    except AccessChanged:
        return False


def _mark_stopped(out: dict[str, dict[str, Any]], stopped: Sequence[str], app: InstalledApp,
                  rows: Sequence[StudioObject], declared: Mapping[str, set[str]]) -> None:
    """SHARE-1g-2. Mark ``write`` on each object of *stopped* that an act of the member
    writes: its own action, or a save of a parent with the object as a line. The door
    looks at the access before the closed keys, so a closed lines key changes nothing."""
    saves = {n for n, one in out.items() if {"create", "update"} & (
        declared.get(n, set()) if n in stopped else set(one["verbs"]))}
    lines = {f.to for p in rows if p.name in saves for f in p.fields
             if f.lines is not None and f.key in app.field_keys(p.name)}
    for name in stopped:
        if name in lines or set(WRITE_VERBS) & declared.get(name, set()):
            out[name]["changed"] = "write"


def can_do(app: InstalledApp, viewer: Viewer,
           rows: Sequence[StudioObject], core: bool) -> dict[str, dict[str, Any]] | None:
    """SHARE-1f. What *viewer* may do on each object of the installed version, or
    None while ``STUDIO_APP_ROLES_ORGS`` leaves the org out. Pure.

    *viewer* comes from :func:`row_viewer`, and *rows* are the stored objects of
    the package, before :meth:`InstalledApp.project`. *core* comes from
    :func:`core_app`. Each entry holds:

    * ``verbs``: the declared verbs of :data:`READ_VERBS` and :data:`WRITE_VERBS`
      that the door runs for some record. The row rule still decides each record.
      An object that a logic module writes has no write verb, and an append-only
      object has no ``update`` and no ``delete``. ``create`` is out when the store
      refuses each create (``objects_store.create_never_saves``), also because a
      newer version added a required field.
    * ``closed``: the installed keys that no write of the member sets
      (``Scope.closed_keys``), and each lines key whose lines the member does not
      write (C13). Empty with no write verb, except for an object whose lines the
      member writes with a parent.
    * ``no_new``: the lines keys that take no new line, because the store refuses
      each create of the child. The member still changes the lines that are there.
    * ``unread``: the installed keys that some record hides from the member on the
      surface ``app`` (``objects_store.unread_keys``). Each key, when the member
      reads no record. The screen then says "Hidden" for a value that is not there.
      ⚠️ With two grants on one ``where`` it names too much. The door shows a key that
      one of the two shows, and ``unread`` still names it. So the screen can say
      "Hidden" for an empty value, and it never says "empty" for a hidden one.

    * ``inside`` (SHARE-1c-3b): only on a line object whose records the member writes
      with a save of the parent: ``{"object": parent, "verbs": [...]}``, of ``create``
      and ``update``. The door asks no declared verb for a line, so such an object can
      have no write verb in ``verbs``.

    * ``changed`` (SHARE-1g-2): what a newer publish stops, or None. ``read``: the access
      of the object changed, so the door answers ``app_changed`` for each act of each
      member. ``write``: the member reads it, and each write that the role has stops for
      the access of a roll-up parent. A write can be a line of a parent too. So a screen asks for an update, and not for a role.

    A changed access gives an entry with no verb, as no role does. ⚠️ ``can``
    holds names and no value, so *viewer* needs no surface (SHARE-2c). A key that
    only the surface withholds (``withheld_keys``) is not in ``closed``, because the
    store takes a write of it. A screen reads it too, on the surface ``app``.

    ⚠️ The answer does not tell these refusals of the door:

    * a need of a connection
    * a write of a key that a rule over unread data blocks (``blocked_keys``),
      and a create that needs a key which a parent object blocks
      (``_block_children``)
    * a delete that a rule over unread data refuses (``_check_delete``)
    * a write of an attached line whose parent record the member only reads
    * each create, when two grants read with one ``where``, one of them writes and
      hides a key, and the other hides nothing. ``no_new`` misses it too
    * a write of a relation to a roll-up parent that the member only reads. When
      the access of that parent changed, the refusal is ``app_changed``
    * an action whose ``set`` pins a key of ``closed``."""
    if viewer.installed is None:
        return None
    declared = _declared_verbs(app)
    out: dict[str, dict[str, Any]] = {}
    by_name = {o.name: o for o in rows}
    shut: dict[str, frozenset[str]] = {}
    # Each line object that the member writes with a save: the parent, the verbs of the
    # parent, and its lines field.
    lined: dict[str, tuple[str, list[str], Any]] = {}
    # The objects whose writes stop, although the role has them.
    stopped: list[str] = []
    # Read once, so the cost grows with the objects and not with their square.
    sources, names = source_scopes(viewer, rows), app.object_names
    for obj in rows:
        if obj.name not in names:
            continue
        known = app.field_keys(obj.name)
        mine = declared.get(obj.name, set())
        verbs: list[str] = []
        closed: frozenset[str] = frozenset()
        no_new: list[str] = []
        unread = known
        changed: str | None = None
        try:
            scope = object_scope(viewer, obj)
            unread = unread_keys(obj, scope, rows, sources) & known
            shut[obj.name] = known & scope.closed_keys()
        except AccessChanged:
            scope = Scope(viewer.email, False)
            changed = "read"
        if scope.reads:
            verbs += [v for v in READ_VERBS if v in mine]
        writer = scope.writes and obj.writer is None and may_save(viewer, obj.name, core)
        if writer and _write_stops(viewer, obj.name, rows):
            stopped.append(obj.name)
        elif writer:
            writes = [v for v in WRITE_VERBS if v in mine
                      and not (obj.append_only and v != "create")]
            if "create" in writes and create_never_saves(obj, scope, rows, sources, known):
                writes.remove("create")
            verbs += writes
            if writes:
                closed = shut[obj.name] | {
                    f.key for f in obj.fields if f.lines is not None and f.key in known
                    and not _saves_lines(viewer, f.to, rows, core)}
            for f in obj.fields if {"create", "update"} & set(writes) else ():
                if f.lines is None or f.key not in known - closed:
                    continue
                child = by_name[str(f.to)]
                lined[child.name] = (obj.name, writes, f)
                if create_never_saves(child, object_scope(viewer, child), rows, sources,
                                      app.field_keys(child.name), link=f.lines):
                    no_new.append(f.key)
        out[obj.name] = {"verbs": verbs, "closed": sorted(closed), "unread": sorted(unread),
                         "no_new": sorted(no_new), "changed": changed}
    _mark_stopped(out, stopped, app, rows, declared)
    # The door asks no declared verb for a line, so a child with no verb is written too.
    for name in lined.keys() & out.keys():
        closed = frozenset(out[name]["closed"]) | shut.get(name, frozenset())
        out[name]["closed"] = sorted(closed)
        parent, saves, line = lined[name]
        # A line that is there changes with an update of its parent, and by an open key.
        changes = ("update" in saves and not by_name[name].append_only
                   and bool(app.field_keys(name) - closed - {line.lines}))
        acts = [*([] if line.key in out[parent]["no_new"] else ["create"]), *(["update"] if changes else [])]
        if acts:
            out[name]["inside"] = {"object": parent, "verbs": acts}
    return out


async def rights_of(db: Any, app: InstalledApp, member: str, org: str | None,
                    rows: Sequence[StudioObject]) -> tuple[dict[str, dict[str, Any]] | None, bool]:
    """SHARE-1c-2b. ``(can, core)`` of *member* on *app*: :func:`can_do` and the *core* that it
    took. The ONE place that joins them, for ``GET /studio/packages/{id}`` and for the pack of the
    chat (:func:`chat_rights`), so the two never say different rights.

    *member* and *org* come from the session, and *rows* are the stored objects of the package.
    ``can`` is None while ``STUDIO_APP_ROLES_ORGS`` leaves the org out. A viewer who writes no
    object gets no write verb, so such a viewer reads no version (BRAIN-9c). SHARE-3a-2b: that
    viewer gets *core* from the manifest in hand, for the words. It opens no right."""
    who = row_viewer(member, app, org)
    named = _open_reads(outside_reads(app.manifest))
    core = (await core_app(db, app, member) if any(may_write(who, name) for name in app.object_names)
            else named.core or named.connections)
    return can_do(app, who, rows, core), core


def version_app(app_id: str, version: int, manifest: Any) -> InstalledApp | None:
    """The app *app_id* at *version* with its stored *manifest*, read as a
    viewer of that version reads it, or None for a manifest that is not a JSON
    object. WS-STU D13c builds a PDF through it, so the PDF is at most as wide
    as a viewer of the live version."""
    found = _manifest(manifest)
    return None if found is None else InstalledApp(id=app_id, version=version, manifest=found)


async def installed_app(db: Any, *, viewer: str, app_id: str) -> InstalledApp | None:
    """The installed version of *app_id* that *viewer* sees, or None.

    *db* is a session that the caller opened with ``tenant_session()``.
    *viewer* is the address of the session member, never request input. A
    viewer that is not an address reads nothing, and the call runs no
    statement, because an org install shows to every caller.
    """
    member = (viewer or "").strip().lower()
    if "@" not in member:
        return None
    return installed(await resolve.visible_installs(db, viewer=member), app_id)


def _skill_objects(manifest: Mapping[str, Any]) -> list[Any]:
    """Each object of *manifest* as ``[name, [key, ...]]``, in the order of
    the manifest: the shape of ``packages_store.list_app_skills``. A value
    keeps its JSON type, so ``skill_packs.build_app`` checks each shape and
    refuses a bad one, as for the owner."""
    found = manifest.get("objects")
    out: list[Any] = []
    for obj in found if isinstance(found, list) else []:
        entry = obj if isinstance(obj, Mapping) else {}
        fields = entry.get("fields")
        keys = [f.get("key") if isinstance(f, Mapping) else None
                for f in (fields if isinstance(fields, list) else [])]
        out.append([entry.get("name"), keys])
    return out


def _skill_actions(manifest: Mapping[str, Any]) -> list[dict[str, Any]]:
    """SHARE-1c-2b. Each action of *manifest* as ``{id, uses, set}``, in its order. ``set`` keeps
    its keys and no value: a value that the owner pinned never leaves with a viewer row."""
    found = manifest.get("actions")
    return [{"id": a.get("id"), "uses": a.get("uses"),
             "set": dict.fromkeys(a["set"]) if isinstance(a.get("set"), Mapping) else None}
            for a in (found if isinstance(found, list) else []) if isinstance(a, Mapping)]


def skill_rows(rows: list[resolve.InstallRow], viewer: str, *,
               limit: int = MAX_APP_SKILLS) -> list[AppSkill]:
    """The skill of each install of *rows* that an install viewer may load in
    chat (WS-STU F10b-3). Pure, and in the order of *rows*.

    *rows* come from ``resolve.visible_installs``, so each app gives its
    widest install, in ``resolve.order_key`` order. A row gives an entry only
    when all of these hold:

    * It has a version, so a draft never gives a skill.
    * *viewer* does not own the app (``resolve.owns``). The owner keeps the
      F10b-1 path, so one app never gives two packs.
    * It is an org install of an approved version
      (``resolve.org_install_approved``, the one test). A group install, a
      share by name and an ``auto`` or a ``pending`` version give none.
    * Its manifest is a JSON object with a ``skill`` object.

    At most *limit* entries. A longer list logs one line with the counts.
    Each entry has ``viewer=True``."""
    out: list[AppSkill] = []
    for row in rows:
        if row.version is None or resolve.owns(row, viewer):
            continue
        if not resolve.org_install_approved(row.scope_kind, row.review_status):
            continue
        manifest = _manifest(row.manifest)
        skill = manifest.get("skill") if manifest is not None else None
        if manifest is None or not isinstance(skill, Mapping):
            continue
        name = manifest.get("name")
        out.append(AppSkill(
            package_id=row.app_id, name=name if isinstance(name, str) else "",
            version=row.version, content_hash=manifest_hash(manifest), skill=dict(skill),
            objects=_skill_objects(manifest), viewer=True,
            declared=_skill_actions(manifest)))
    if len(out) > limit:
        _log.info("studio.app_skill.viewer_capped", found=len(out), kept=limit)
        out = out[:limit]
    return out


async def app_skills(db: Any, *, viewer: str,
                     rows: list[resolve.InstallRow] | None = None) -> list[AppSkill]:
    """The skill of the installed version of each app that *viewer* sees and
    does not own, for the chat (WS-STU F10b-3, :func:`skill_rows`).

    *db* is the tenant session of the turn, and the caller opens a SAVEPOINT.
    *viewer* is the verified member of the run, never request input. A viewer
    that is not an address reads nothing and runs no statement. BRAIN-1: *rows*
    are the ``visible_installs`` of this member that the turn read already."""
    member = (viewer or "").strip().lower()
    if "@" not in member:
        return []
    if rows is None:
        rows = await resolve.visible_installs(db, viewer=member)
    return skill_rows(rows, member)


async def chat_rights(db: Any, skill: AppSkill, *, viewer: str, org: str,
                      rows: list[resolve.InstallRow]) -> dict[str, dict[str, Any]] | None:
    """SHARE-1c-2b. The ``can`` of *viewer* on the app of *skill*, for its pack in the chat, or
    None. It is the ``can`` of the package route (:func:`rights_of`).

    *rows* are the ``visible_installs`` of this member. None when they show another version than
    *skill* holds: the pack then speaks of a version that does not run. The caller opens a
    SAVEPOINT and checks the flag. *viewer* and *org* are of the run, never request input."""
    member = (viewer or "").strip().lower()
    app = installed(rows, skill.package_id) if "@" in member else None
    if app is None or app.version != skill.version:
        return None
    stored = await list_objects(db, app.id)
    return (await rights_of(db, app, member, org, stored))[0]
