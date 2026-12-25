"""App roles and row rules of a Studio object (WS-STU C8a).

Spec: ``project-docs/specs/ai_studio.md`` §19.7 and the §14 C8a row.

**The grammar.** A manifest names its roles at the top (``roles``). An object
takes ``access``, a list of one grant for each role::

    "roles": ["hr", "manager", "employee"],
    "objects": [{"name": "payslip", "access": [
      {"role": "hr", "read": "all", "write": "all"},
      {"role": "manager", "read": {"where": "manager = $me"}},
      {"role": "employee", "read": {"where": "employee = $me"}, "hide": ["bank_account"]}
    ]}]

``read`` is ``"all"`` or ``{"where": "<person field> = $me"}``, and nothing
else. The field is a hot ``person`` field with no ``many``. ``write`` is
``"all"`` or absent: v1 has no row rule for a write. ``hide`` is a list of
field keys. An object with no ``access`` is open: each member reads and writes
it, as before C8a.

**The rules of a viewer (owner approved, 2026-11-11).**

* The package owner passes every rule.
* A viewer with many roles gets the UNION of their reads. A record is
  readable when one grant of the viewer reads it.
* A key is hidden on a record when EACH grant that reads that record hides it.
  So a grant that reads all and hides nothing shows each key on each record.
* A filter, a sort and a write refuse a key that a grant of the viewer hides
  (:meth:`Scope.maybe_hidden`), unless a grant that reads all shows it.
* A formula target that reads a hidden key is hidden too. A roll-up target is
  hidden unless the viewer reads every record of the source and sees each
  key that the roll-up reads (:func:`rollup_hidden`).
* C19. A lookup target is hidden as a roll-up target is: the viewer must read
  every record of the table and see each key and the read field. A lookup of a
  hidden key is hidden too, as a formula is (:func:`with_formulas`). A lookup
  with a hidden target is tainted (:func:`tainted_rules`), so the viewer cannot
  write a key that it reads, and its refusal shows no row of the table.
* A create or an update must leave a record that the viewer can read
  (:meth:`Scope.sees`), as ``WITH CHECK`` does for RLS.

**Fix round 1 (2026-11-11), the rules of a write.** :meth:`Scope.write_problem`
and :func:`blocked_keys` hold them.

* The write right is decided for each record: ONE grant must both read the
  record and write. A change and a delete need it before the write, and a
  create and a change need it after.
* A viewer with no grant that reads all and writes cannot change a person
  field that a ``where`` of the object reads, unless a write grant of the
  viewer reads that field. An update must not make more grants read the
  record. So no write shows the viewer more of a record.
* A viewer cannot write a key that a rule reads together with data that the
  viewer cannot read (:func:`blocked_keys`), because the refusal would show
  that data by bisection.

**The installed access of a viewer (SHARE-1a, task 6550).** The gateway gives a
member who reads through an install a :class:`Viewer` with ``installed``: the
grants of each object, as the INSTALLED version declares them. ``installed``
None means that no install binds the viewer, and each rule above holds as
written. With ``installed`` set, :func:`scope_for` adds four rules:

* An object that the installed version does not declare gives no access.
* The installed grants must equal the stored grants, which come from the newest
  publish. A difference raises :class:`AccessChanged`. For the source of a
  roll-up or a lookup, :func:`source_scope` gives a closed scope instead, so
  the target is hidden.
* An object with no ``access`` is open to read. Only the reserved role
  :data:`EDITOR` writes it, and no manifest can declare it.
* An object with ``access`` follows its grants, and ``EDITOR`` adds nothing.

SHARE-1a also adds one rule to each write (:meth:`Scope.unwritable`). A read
role never widens a write role. So a write cannot change a key that each
matching write grant hides, also when another role shows the key.

**The right to a sensitive field (SHARE-2b, task 6586).** A grant names in
``reveal`` the sensitive fields that its role may read. :func:`scope_for` adds
each other sensitive field to the ``hide`` of the grant. So each rule above
binds a sensitive field with no second path, and a key in ``hide`` and in
``reveal`` stays hidden. The owner has each right. An open object has no roles,
so each member has the right to its ``personal`` fields.

**Where a value may go (SHARE-2c, task 6587).** The right is not the reach.
``Viewer.surface`` names where the answer goes, and :func:`withheld_keys` names
each value that leaves the answer of a viewer who HAS the right:

* ``app``: each value.
* ``chat``: a ``personal`` value of an object with ``access``. A ``restricted``
  one reads :data:`MARK`. A sensitive value of an open object is absent.
* ``search``, ``export``, ``logic`` and None: no sensitive value.

The surface binds a read, a query and a refusal text, for the owner too. It never
binds the right to write. ⚠️ Only the action door and the CSV import give ``app``,
each after the direct proof. A viewer with no surface is as strict as ``export``.

**One module of the grammar.** A2 (``studio_manifest.py``) and the object
store (``gateway/studio/objects_store.py``) each call :func:`parse_access` and
:func:`check_access_fit`, and neither keeps a copy. The store applies the
scope in its one reader and its one writer. Pure: no gateway import, no SQL
and no I/O.

**Tenancy (D12, D15).** A role is a projection of the D12 grant grammar, never
a third mechanism. Tenancy stays the row (``organization_id`` and RLS). A
viewer's roles come from the install (SHARE-1a) and the email from the session,
never from request input. ⚠️ RLS stays org-only, so a row rule is an
app-level check. The one-reader fence and the R8 suite hold it.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from dataclasses import field as dc_field
from typing import Any

from acb_common.studio_fields import (
    MAX_FIELDS_PER_OBJECT,
    NAME_PATTERN,
    NORMAL,
    RESTRICTED,
    FieldSpec,
    storable_text,
)
from acb_common.studio_rules import (
    FORMULA,
    GROUP_SUM_MIN,
    HIERARCHY,
    LOOKUP,
    ROLLUP,
    STATE_MACHINE,
    UNIQUE,
    Rule,
    rule_reads,
    source_reads,
)

#: The roles of one package, and the grants of one object.
MAX_ROLES = 16
#: The one value of a grant that reads or writes every record.
ALL = "all"
#: The marker of the viewer in a ``where``.
ME = "$me"
#: SHARE-1a. The reserved role that writes an object with no ``access``. An
#: install maps members to it. The ``+`` keeps it out of :data:`_NAME_RE`, so
#: no manifest can declare it, and a declared role ``editor`` is a plain role.
EDITOR = "+editor"
#: SHARE-2c. The surfaces: where the answer of one read goes.
SURFACE_APP = "app"
SURFACE_CHAT = "chat"
SURFACE_SEARCH = "search"
SURFACE_EXPORT = "export"
SURFACE_LOGIC = "logic"
SURFACES = frozenset({SURFACE_APP, SURFACE_CHAT, SURFACE_SEARCH, SURFACE_EXPORT, SURFACE_LOGIC})
#: SHARE-2c. What a chat reads in the place of a ``restricted`` value.
MARK = "[restricted]"
#: The JSON text of the grants of one object, in bytes. The CHECK
#: ``studio_objects_access_shape`` holds the same number, so a publish over it
#: gets a sync problem and never a database fault.
MAX_ACCESS_BYTES = 16_384

_NAME_RE = re.compile(NAME_PATTERN, re.ASCII)
#: ``<field> = $me``, with optional spaces around ``=``. `fullmatch` only.
_WHERE_RE = re.compile(rf"\s*({NAME_PATTERN})\s*=\s*\$me\s*", re.ASCII)
_GRANT_KEYS = frozenset({"role", "read", "write", "hide", "reveal"})


class AccessError(ValueError):
    """One refused declaration of roles or access: a path and one sentence.

    ``path`` is relative to the manifest key, as ``[1].read``. The sentence
    names no record value."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(message)
        self.path = path
        self.message = message


class AccessChanged(Exception):
    """SHARE-1a. The grants of the object *name* differ between the installed
    version of the viewer and the newest publish. So no rule of either version
    is safe to apply, and the read or the write stops.

    ⚠️ It is no subclass of a store error on purpose. A handler that turns a
    store refusal into "not found" never swallows it."""

    def __init__(self, name: str) -> None:
        super().__init__("The access rules of this app changed after it was installed.")
        self.name = name


@dataclass(frozen=True)
class Grant:
    """The grant of one role on one object, after :func:`parse_access`.

    ``where`` is the key of the person field of a row rule, or None when the
    grant reads all. ``write`` is True for ``"write": "all"``."""

    role: str
    where: str | None = None
    write: bool = False
    hide: tuple[str, ...] = ()
    #: SHARE-2a. The sensitive fields that the role may read (:func:`scope_for`).
    reveal: tuple[str, ...] = ()

    def stored(self) -> dict[str, Any]:
        """The JSON of this grant, as the store keeps it."""
        out: dict[str, Any] = {"role": self.role,
                               "read": ALL if self.where is None else {"where": f"{self.where} = {ME}"}}
        if self.write:
            out["write"] = ALL
        if self.hide:
            out["hide"] = list(self.hide)
        if self.reveal:
            out["reveal"] = list(self.reveal)
        return out


@dataclass(frozen=True)
class Viewer:
    """The member that reads or writes, and the roles of the member in the
    package (SHARE-1a resolves them from the install).

    The email is the lower-case address, as ``studio_fields._person`` stores
    it. The caller takes it from the session (``user.email``), never from a
    body. A role is a name of the manifest ``roles``.

    SHARE-1a: *installed* holds the grants of each object that the installed
    version declares, by name, and None for an open object. With no
    *installed*, no install binds the viewer (see the module docstring).

    SHARE-2c: *surface* is one of :data:`SURFACES`, or None for a caller that
    names none. None shows no sensitive value."""

    email: str
    roles: frozenset[str] = frozenset()
    installed: Mapping[str, tuple[Grant, ...] | None] | None = dc_field(default=None, hash=False)
    surface: str | None = None

    def __post_init__(self) -> None:
        if self.surface is not None and self.surface not in SURFACES:
            raise ValueError("A surface is one of the surfaces of this module, or None.")
        email = self.email if isinstance(self.email, str) else ""
        clean = email.strip().lower()
        if "@" not in clean or not storable_text(clean) or len(clean) > 254:
            raise ValueError("A viewer is the email address of a member.")
        roles = frozenset(self.roles)
        if not all(isinstance(r, str) and (r == EDITOR or _NAME_RE.fullmatch(r))
                   for r in roles):
            raise ValueError("A role is lower-case letters, digits and _, a letter first.")
        object.__setattr__(self, "email", clean)
        object.__setattr__(self, "roles", roles)


# --- the declaration --------------------------------------------------------


def parse_roles(raw: Any) -> tuple[str, ...]:
    """The ``roles`` of a manifest. None means no roles. Raises :class:`AccessError`."""
    if raw is None:
        return ()
    if not isinstance(raw, list) or len(raw) > MAX_ROLES:
        raise AccessError("", f"`roles` is a list of at most {MAX_ROLES} role names.")
    seen: set[str] = set()
    for i, role in enumerate(raw):
        if not isinstance(role, str) or not _NAME_RE.fullmatch(role):
            raise AccessError(
                f"[{i}]", "A role is lower-case letters, digits and _, a letter first, at most 48.")
        if role in seen:
            raise AccessError(f"[{i}]", f"Role `{role}` is listed twice. Each must be unique.")
        seen.add(role)
    return tuple(raw)


def _read(path: str, value: Any) -> str | None:
    """The person field of a ``where``, or None for ``"all"``."""
    if value == ALL:
        return None
    if isinstance(value, Mapping) and set(value) == {"where"} and isinstance(value["where"], str):
        found = _WHERE_RE.fullmatch(value["where"])
        if found is not None:
            return found.group(1)
    raise AccessError(
        f"{path}.read", 'A read is "all" or {"where": "<person field> = $me"}, and nothing else.')


def _keys(path: str, name: str, value: Any) -> tuple[str, ...]:
    """The field keys of ``hide`` or of ``reveal``. *name* is the key of the grant."""
    if value is None:
        return ()
    shape = f"`{name}` is a list of field keys of this object."
    if not isinstance(value, list) or len(value) > MAX_FIELDS_PER_OBJECT:
        raise AccessError(f"{path}.{name}", shape)
    for j, key in enumerate(value):
        if not isinstance(key, str) or not _NAME_RE.fullmatch(key):
            raise AccessError(f"{path}.{name}[{j}]", shape)
    if len(set(value)) != len(value):
        raise AccessError(f"{path}.{name}", f"`{name}` names each field once.")
    return tuple(value)


def _grant(path: str, spec: Any, roles: Collection[str] | None) -> Grant:
    if not isinstance(spec, Mapping):
        raise AccessError(path, "A grant is an object with `role` and `read`.")
    extra = sorted(str(k) for k in spec if k not in _GRANT_KEYS)
    if extra:
        safe = extra[0] if _NAME_RE.fullmatch(extra[0]) else "?"
        raise AccessError(f"{path}.{safe}", f"`{safe}` is not a key of a grant. Remove it.")
    role = spec.get("role")
    if not isinstance(role, str) or not _NAME_RE.fullmatch(role):
        raise AccessError(f"{path}.role", "A grant names one role of the manifest `roles`.")
    if roles is not None and role not in roles:
        raise AccessError(f"{path}.role", f"Role `{role}` is not declared in `roles`.")
    if "read" not in spec:
        raise AccessError(f"{path}.read", "A grant needs `read`.")
    where = _read(path, spec["read"])
    write = spec.get("write")
    if write is not None and write != ALL:
        raise AccessError(f"{path}.write", 'A write is "all" in v1, or no write at all.')
    return Grant(role, where, write == ALL, _keys(path, "hide", spec.get("hide")),
                 _keys(path, "reveal", spec.get("reveal")))


def parse_access(raw: Any, roles: Collection[str] | None = None) -> tuple[Grant, ...] | None:
    """The grants of one object, or None when the object has no ``access``.

    *roles* is the ``roles`` of the manifest. With None, a role passes on its
    shape alone: the store runs this check again at a publish, after A2 ran
    it with the roles. An empty list is refused, because it would read as
    "open" to one reader and "closed" to another. Raises :class:`AccessError`.
    """
    if raw is None:
        return None
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_ROLES:
        raise AccessError("", f"`access` is a list of 1 to {MAX_ROLES} grants, one for each role.")
    grants = [_grant(f"[{i}]", spec, roles) for i, spec in enumerate(raw)]
    seen: set[str] = set()
    for i, grant in enumerate(grants):
        if grant.role in seen:
            raise AccessError(f"[{i}].role", f"Role `{grant.role}` has two grants. Give it one.")
        seen.add(grant.role)
    # The jsonb text form has the separators of json.dumps, so this is the count
    # of the CHECK `octet_length(access::text)`.
    stored = json.dumps([g.stored() for g in grants], ensure_ascii=False)
    if len(stored.encode("utf-8")) > MAX_ACCESS_BYTES:
        raise AccessError("", f"`access` holds at most {MAX_ACCESS_BYTES} bytes of JSON. "
                              "Hide fewer fields.")
    return tuple(grants)


def check_access_fit(grants: Sequence[Grant] | None, fields: Sequence[FieldSpec],
                     vias: Collection[str] = ()) -> None:
    """Refuse a grant that does not fit the *fields* of the object. A ``where``
    names a hot ``person`` field with no ``many``, and ``hide`` names fields of
    the object. Raises :class:`AccessError`.

    Fix round 4 (rule 19). *vias* are the fields of this object that link each
    line to its record, for each lines relation that names it. A save of the
    lines compares that field with the record, so a grant cannot hide it."""
    by_key = {f.key: f for f in fields}
    for i, grant in enumerate(grants or ()):
        if grant.where is not None:
            field = by_key.get(grant.where)
            if field is None or field.type != "person" or field.many:
                raise AccessError(
                    f"[{i}].read", f"A `where` names a person field of this object. `{grant.where}` is not one.")
            if not field.hot:
                raise AccessError(
                    f"[{i}].read", f"Field `{grant.where}` must be hot, because a row rule reads it. Turn it hot.")
        for key in grant.hide:
            if key not in by_key:
                raise AccessError(f"[{i}].hide", f"`{key}` is not a field of this object.")
            if key in vias:
                raise AccessError(f"[{i}].hide", f"`{key}` links each line to its record, so a "
                                  "grant cannot hide it. A save of the lines compares it.")
        for key in grant.reveal:
            if key not in by_key:
                raise AccessError(f"[{i}].reveal", f"`{key}` is not a field of this object.")


def access_reads(grants: Sequence[Grant] | None) -> frozenset[str]:
    """The person fields that the row rules read. They stay hot while a grant
    reads them."""
    return frozenset(g.where for g in grants or () if g.where is not None)


def stored_access(raw: Any) -> tuple[Grant, ...] | None:
    """The grants of the ``access`` column, or None for an open object.

    ⚠️ It fails closed. A stored grant that this code cannot read grants
    nothing, so its role reads nothing. A column that is not a list grants
    nothing to any role. Only the owner then reads the object."""
    if raw is None:
        return None
    if not isinstance(raw, list):
        return ()
    out: list[Grant] = []
    for spec in raw:
        try:
            out.append(_grant("", spec, None))
        except AccessError:
            continue
    return tuple(out)


def same_access(a: Sequence[Grant] | None, b: Sequence[Grant] | None) -> bool:
    """SHARE-1a. True when the PARSED grants *a* and *b* give the same access.
    None is an open object, and it equals only None. The order of the grants
    and the order of ``hide`` and of ``reveal`` change nothing."""
    if a is None or b is None:
        return a is None and b is None

    def form(grants: Sequence[Grant]) -> frozenset[tuple[Any, ...]]:
        return frozenset((g.role, g.where, g.write, frozenset(g.hide), frozenset(g.reveal))
                         for g in grants)

    return len(a) == len(b) and form(a) == form(b)


# --- the scope of one viewer ------------------------------------------------


@dataclass(frozen=True)
class Scope:
    """What one viewer may do on one object.

    ``open`` is True for the owner and for an object with no ``access``: no
    rule binds. Else ``grants`` holds the grants of the viewer's roles, and an
    empty tuple reads nothing."""

    me: str
    open: bool
    grants: tuple[Grant, ...] = ()
    #: Fix round 1 (P1-2). Each person field that a ``where`` of the object
    #: reads, in the grants of every role. A write of one can move a record
    #: into a grant that hides less.
    guarded: frozenset[str] = frozenset()
    #: Fix round 2 (P1-B). The rules of the object. A hide also hides each
    #: formula target that reads it (:func:`with_formulas`), so a roll-up over a
    #: source reads the effective hidden keys of the source.
    rules: tuple[Rule, ...] = ()

    @property
    def read_all(self) -> bool:
        """True when the viewer reads every record of the object."""
        return self.open or any(g.where is None for g in self.grants)

    @property
    def where_keys(self) -> tuple[str, ...]:
        """The person fields of the viewer's row rules, each once, sorted. The
        store reads a record when one of them holds the viewer."""
        return tuple(sorted({g.where for g in self.grants if g.where is not None}))

    @property
    def reads(self) -> bool:
        """True when the viewer reads at least one record."""
        return self.read_all or bool(self.where_keys)

    @property
    def row_bound(self) -> bool:
        """True when a row rule binds each read: the store adds the ``where``."""
        return not self.read_all

    @property
    def writes(self) -> bool:
        """True when a grant of the viewer writes. Each record still needs a
        grant that reads it AND writes (:meth:`may_write`)."""
        return self.open or any(g.write for g in self.grants)

    @property
    def write_all(self) -> bool:
        """True when a grant of the viewer reads every record and writes."""
        return self.open or any(g.write and g.where is None for g in self.grants)

    @property
    def write_keys(self) -> tuple[str, ...]:
        """The person fields of the viewer's grants that write with a row rule."""
        return tuple(sorted({g.where for g in self.grants if g.write and g.where is not None}))

    def _matching(self, data: Mapping[str, Any]) -> list[Grant]:
        return [g for g in self.grants if g.where is None or data.get(g.where) == self.me]

    def sees(self, data: Mapping[str, Any]) -> bool:
        """True when the viewer reads the record *data*."""
        return self.open or bool(self._matching(data))

    def may_write(self, data: Mapping[str, Any]) -> bool:
        """Fix round 1 (P1-1). True when ONE grant of the viewer both reads the
        record *data* and writes. A grant that reads and does not write gives
        no write, also beside a grant that writes other records."""
        return self.open or any(g.write for g in self._matching(data))

    def covering(self, data: Mapping[str, Any]) -> frozenset[str]:
        """The roles whose grants read the record *data*."""
        return frozenset(g.role for g in self._matching(data))

    def write_problem(self, before: Mapping[str, Any] | None,
                      after: Mapping[str, Any] | None) -> tuple[str, str | None] | None:
        """Why the viewer may not make one write, as ``(code, key)``, or None.

        *before* is None for a create, and *after* is None for a delete. The
        codes are ``row`` (no grant reads and writes the record), ``leaves``
        (the write leaves a record that no grant of the viewer writes),
        ``guarded`` (P1-2: a write of a person field that a ``where`` reads,
        by a viewer with no grant that writes all, unless a write grant of
        the viewer reads that field) and ``widens`` (a write that shows the
        viewer more of the record, or that makes more grants read it). The
        owner and a viewer of an open object get None.

        Fix round 3. A create holds no data that the viewer cannot read, so
        it is ``widens`` only when a grant that reads the new record hides a
        key that the record shows, because another grant that reads it shows
        that key (:meth:`create_widens`).

        Fix round 2 (P1-A). The hide check runs for EVERY viewer that a rule
        binds, a grant that writes all too: the keys hidden on the record
        before a change must stay hidden after it. A create starts from
        :meth:`maybe_hidden`, the most that a record may hide from the
        viewer. So no write moves a record into a grant that hides less. A
        grant that hides nothing still writes every record."""
        if self.open:
            return None
        if before is not None and not self.may_write(before):
            return ("row", None)
        if after is None:
            return None
        if not self.may_write(after):
            return ("leaves", None)
        if not self.write_all:
            old = before or {}
            for key in sorted(self.guarded - set(self.write_keys)):
                if old.get(key) != after.get(key):
                    return ("guarded", key)
        if before is None:
            if self.create_widens(after):
                return ("widens", None)
        elif self.hidden_for(before) - self.hidden_for(after):
            return ("widens", None)
        if self.write_all:
            return None
        if before is not None and not self.covering(after) <= self.covering(before):
            return ("widens", None)
        return None

    def hidden_for(self, data: Mapping[str, Any]) -> frozenset[str]:
        """The keys hidden on the record *data*: the keys that EACH grant that
        reads it hides. A record that no grant reads hides every key."""
        if self.open:
            return frozenset()
        matching = self._matching(data)
        if not matching:
            return frozenset(data)
        hidden = frozenset(matching[0].hide)
        for grant in matching[1:]:
            hidden &= frozenset(grant.hide)
        return hidden

    def unwritable(self, data: Mapping[str, Any]) -> frozenset[str]:
        """SHARE-1a. The keys that EACH grant hides that reads the record
        *data* AND writes. A second role that only reads can show such a key,
        and it gives no right to write it. Empty for an open scope, and for a
        record that no write grant matches (:meth:`write_problem` refuses it)."""
        writers = [frozenset(g.hide) for g in self._matching(data) if g.write]
        if self.open or not writers:
            return frozenset()
        return writers[0].intersection(*writers[1:])

    def write_hides(self) -> frozenset[str]:
        """The keys that EACH write grant of the viewer hides. Empty for an open
        scope, and for a viewer with no write grant."""
        writers = [frozenset(g.hide) for g in self.grants if g.write]
        return frozenset() if self.open or not writers else writers[0].intersection(*writers[1:])

    def closed_keys(self) -> frozenset[str]:
        """SHARE-1f. The keys that no write of the viewer sets, on any record: the
        keys of :meth:`maybe_hidden`, the keys that EACH write grant hides, and
        the person fields that :meth:`write_problem` guards. Empty for an open
        scope. A form leaves them out, and an upload to one is refused."""
        if self.open:
            return frozenset()
        out = self.maybe_hidden() | self.write_hides()
        return out if self.write_all else out | (self.guarded - set(self.write_keys))

    def create_widens(self, data: Mapping[str, Any]) -> bool:
        """Fix round 3 (rule 5). True when a grant that reads the new record
        *data* hides a key that another grant that reads it shows. The new
        record would then show the viewer more than that grant does. A key
        that a grant which reads all shows (one out of :meth:`maybe_hidden`)
        counts for nothing, because the viewer sees it on each record. A
        record that one grant reads passes."""
        if self.open:
            return False
        shown, most = self.hidden_for(data), self.maybe_hidden()
        return any((frozenset(g.hide) & most) - shown for g in self._matching(data))

    def maybe_hidden(self) -> frozenset[str]:
        """The keys that some record may hide from the viewer: each key that a
        grant hides, less each key that a grant which reads all shows. A
        filter, a sort and a write refuse them."""
        if self.open:
            return frozenset()
        hidden = frozenset(k for g in self.grants for k in g.hide)
        for grant in self.grants:
            if grant.where is None:
                hidden &= frozenset(grant.hide)
        return hidden

    def shows_all(self, keys: Collection[str]) -> bool:
        """True when the viewer reads every record and sees each of *keys* on
        each one. A roll-up of a source needs it (:func:`rollup_hidden`).

        Fix round 2 (P1-B): a grant hides each formula target of a key that it
        hides too, so a roll-up of a formula of a hidden key is hidden."""
        if self.open:
            return True
        wanted = set(keys)
        return any(g.where is None and not wanted & with_formulas(frozenset(g.hide), self.rules)
                   for g in self.grants)


#: SHARE-1a. The scope of an open object for a member who is no editor: one
#: grant that reads each record, hides nothing and writes nothing. So
#: ``Scope.open`` keeps its one meaning: no rule binds. The name of the role is
#: empty, so no role of a manifest equals it.
_READ_ONLY = Grant("")


def _bound(grant: Grant, sensitive: frozenset[str]) -> Grant:
    """SHARE-2b. *grant* with each key of *sensitive* that it does not reveal in
    its ``hide``. A grant with nothing to add stays the same object."""
    more = sensitive - frozenset(grant.reveal) - frozenset(grant.hide)
    return replace(grant, hide=(*grant.hide, *sorted(more))) if more else grant


def withheld_keys(levels: Mapping[str, str], surface: str | None, *, owner: bool,
                  is_open: bool) -> frozenset[str]:
    """SHARE-2c. The keys of *levels* (the level of each sensitive field of one
    object) whose value leaves the answer of a viewer who HAS the right to it,
    on *surface* (``Viewer.surface``).

    ⚠️ This is the ONE seam of the surface. It binds the owner and an open object
    (*is_open*) too. An open object holds no ``restricted`` field, so a level
    there that this code does not know shows on ``app`` to the owner only."""
    if surface == SURFACE_APP:
        return frozenset(k for k, v in levels.items() if is_open and not owner and v == RESTRICTED)
    if surface == SURFACE_CHAT:
        return frozenset(k for k, v in levels.items() if is_open or v == RESTRICTED)
    return frozenset(levels)


def reach_by_role(grants: Collection[Grant] | None,
                  levels: Mapping[str, str]) -> dict[str, dict[str, int]]:
    """BRAIN-4b. The fields that each role of *grants* reads, by *levels* (the level of
    EACH field): 1 in the app only, 2 in the chat also. The name "" is each person with
    the app, for an open object. It compares two versions of an app for the card of a
    restore. It reads no record and gives no value, and it builds no :class:`Viewer`."""
    secret = {k: v for k, v in levels.items() if v != NORMAL}

    def seen(keys: Collection[str], is_open: bool) -> dict[str, int]:
        app = set(keys) - withheld_keys(secret, SURFACE_APP, owner=False, is_open=is_open)
        chat = app - withheld_keys(secret, SURFACE_CHAT, owner=False, is_open=is_open)
        return {k: 2 if k in chat else 1 for k in app}

    if grants is None:
        return {"": seen(set(levels), True)}
    return {g.role: seen(set(levels) - set(_bound(g, frozenset(secret)).hide), False) for g in grants}


def marked_keys(levels: Mapping[str, str], surface: str | None, *, is_open: bool) -> frozenset[str]:
    """SHARE-2c. The keys of :func:`withheld_keys` that read :data:`MARK` and are
    not absent: the ``restricted`` keys of an object with ``access``, on ``chat``."""
    if surface != SURFACE_CHAT or is_open:
        return frozenset()
    return frozenset(k for k, v in levels.items() if v == RESTRICTED)


def quiet_keys(levels: Mapping[str, str], surface: str | None) -> frozenset[str]:
    """SHARE-2c. The keys that no refusal text of a rule may follow: each
    sensitive key, on each surface but ``app``."""
    return frozenset() if surface == SURFACE_APP else frozenset(levels)


def holds_mark(value: Any) -> bool:
    """SHARE-2c. True when *value* is :data:`MARK`, or holds it in a list or an
    object. A write that sends it would store the mark over the value.

    Task 6776. It is a loop, never a call to itself: it reads the body of a
    caller before any limit, so a very deep body must give an answer."""
    rest = [value]
    while rest:
        item = rest.pop()
        if isinstance(item, str):
            if item.strip() == MARK:
                return True
        elif isinstance(item, Mapping):
            rest.extend(item.values())
        elif isinstance(item, (list, tuple)):
            rest.extend(item)
    return False


def scope_for(grants: Sequence[Grant] | None, viewer: Viewer, *, owner: bool,
              rules: Sequence[Rule] = (), name: str | None = None,
              sensitive: Collection[str] = ()) -> Scope:
    """The scope of *viewer* on an object with the stored *grants* and the
    *rules* of the object. *owner* is True when the viewer owns the package.
    The store decides it from the package row, never from the caller.

    SHARE-1a: *name* is the name of the object. With ``viewer.installed``, an
    object that it does not hold gives a closed scope, and so does a call with
    no *name*. Grants that differ from the installed ones raise
    :class:`AccessChanged`.

    SHARE-2b: *sensitive* holds the keys of the sensitive fields of the object,
    from the STORED levels. A grant that does not reveal one hides it. ⚠️ A
    caller that reads or writes a value must pass them. A caller that asks only
    for the row rule needs none."""
    if owner:
        return Scope(viewer.email, True)
    roles = viewer.roles
    if viewer.installed is not None:
        if name is None or name not in viewer.installed:
            return Scope(viewer.email, False)
        if not same_access(viewer.installed[name], grants):
            raise AccessChanged(name)
        if grants is None and EDITOR not in roles:
            return Scope(viewer.email, False, (_READ_ONLY,), rules=tuple(rules))
        # A version from before the reserved name can declare it as a role.
        roles = roles - {EDITOR}
    if grants is None:
        return Scope(viewer.email, True)
    keys = frozenset(sensitive)
    return Scope(viewer.email, False, tuple(_bound(g, keys) for g in grants if g.role in roles),
                 access_reads(grants), tuple(rules))


def source_scope(grants: Sequence[Grant] | None, viewer: Viewer, *, name: str,
                 rules: Sequence[Rule] = (), sensitive: Collection[str] = ()) -> Scope:
    """SHARE-1a. The scope of a viewer who is not the owner on the source *name*
    of a roll-up or a lookup. Grants that differ from the installed ones give a
    closed scope, so :func:`rollup_hidden` hides the target."""
    try:
        return scope_for(grants, viewer, owner=False, rules=rules, name=name,
                         sensitive=sensitive)
    except AccessChanged:
        return Scope(viewer.email, False)


def rollup_hidden(rules: Sequence[Rule], sources: Mapping[str, Scope]) -> frozenset[str]:
    """The roll-up and lookup (C19) targets of an object that the viewer may
    not read. A roll-up adds the records of its source, and a lookup picks one
    row of its table from all of them. So a target shows only to a viewer who
    reads every record of the source and sees each key that the rule reads. A
    source with no scope in *sources* hides the target (it fails closed)."""
    out: set[str] = set()
    for rule in rules:
        if rule.kind not in (ROLLUP, LOOKUP) or rule.target is None:
            continue
        scope = sources.get(str(rule.source))
        if scope is None or not scope.shows_all(source_reads(rule)):
            out.add(rule.target)
    return frozenset(out)


def rollup_withheld(rules: Sequence[Rule], sources: Mapping[str, frozenset[str]]) -> frozenset[str]:
    """SHARE-2b. The roll-up and lookup targets that read a key which the
    surface of the viewer does not get from the source (:func:`withheld_keys`). *sources* holds
    those keys for each source."""
    return frozenset(str(r.target) for r in rules if r.kind in (ROLLUP, LOOKUP)
                     and sources.get(str(r.source), frozenset()) & set(source_reads(r)))


def with_formulas(hidden: frozenset[str], rules: Sequence[Rule]) -> frozenset[str]:
    """*hidden* and each formula target that reads a hidden key, directly or
    through another formula. A formula of a hidden key would show the key. A
    lookup (C19) of a hidden key counts as a formula, because its row shows
    the key."""
    if not hidden:
        return hidden
    out = set(hidden)
    formulas = [r for r in rules if r.kind in (FORMULA, LOOKUP) and r.target is not None]
    grown = True
    while grown:
        grown = False
        for rule in formulas:
            if rule.target not in out and rule_reads(rule) & out:
                out.add(str(rule.target))
                grown = True
    return frozenset(out)


def _inputs(key: str, rules: Sequence[Rule]) -> set[str]:
    """*key* and each key that a formula of it reads, through each formula. A
    lookup (C19) counts as a formula: a change of a key that it reads changes
    its target."""
    out, todo = {key}, [key]
    while todo:
        here = todo.pop()
        for rule in rules:
            if rule.kind in (FORMULA, LOOKUP) and rule.target == here:
                for read in rule_reads(rule) - out:
                    out.add(read)
                    todo.append(read)
    return out


def close_inputs(keys: Collection[str], rules: Sequence[Rule]) -> frozenset[str]:
    """Fix round 3. *keys*, and each key that a formula of one of them reads,
    through each formula. A change of such an input changes the key."""
    out: set[str] = set()
    for key in keys:
        out |= _inputs(str(key), rules)
    return frozenset(out)


#: The rules that read records past the row rule of the viewer.
_ACROSS = (UNIQUE, GROUP_SUM_MIN, HIERARCHY)


def tainted_rules(scope: Scope, rules: Sequence[Rule], hidden: frozenset[str]) -> frozenset[str]:
    """Fix round 3. The names of the rules that answer from data that *scope*
    cannot read. *hidden* is what the viewer may not see of the object
    (``_View.maybe_hidden``). A rule is tainted when it reads a key of
    *hidden*. A ``unique``, a ``group_sum_min`` and a ``hierarchy`` are tainted
    too for a viewer that cannot read every record, because each reads other
    records. A lookup (C19) is tainted when its target is in *hidden*, because
    it reads a table that the viewer may not read. The owner and a viewer of an
    open object with nothing hidden get none."""
    if scope.open and not hidden:
        return frozenset()
    return frozenset(rule.name for rule in rules
                     if rule_reads(rule) & hidden or (rule.kind in _ACROSS and scope.row_bound)
                     or (rule.kind == LOOKUP and rule.target in hidden))


def blocked_keys(scope: Scope, rules: Sequence[Rule], hidden: frozenset[str],
                 readers: Sequence[Rule] = ()) -> frozenset[str]:
    """The keys that *scope* may not write, because a rule would answer from
    data that the viewer cannot read (fix rounds 1 to 3).

    The invariant (fix round 3): for a viewer who is not the owner, the
    outcome of a write must not follow any value that the viewer cannot
    read, directly or through a chain. *rules* are the rules of the object,
    *hidden* is what the viewer may not see of it (``_View.maybe_hidden``),
    and *readers* are the roll-ups of other objects that read this object.

    * Each tainted rule (:func:`tainted_rules`) blocks each key that it reads.
      A state machine blocks only its field, because a guard runs on a move.
    * A roll-up that reads this object blocks each key that it reads here,
      unless the viewer reads every record and sees each of those keys.
    * The closure: a blocked key that a formula fills blocks each input of
      the formula, through each formula (:func:`close_inputs`). The store adds
      the second closure, from a blocked roll-up target of a parent to the
      keys that the roll-up reads in the child (``_block_children``).

    A ``unique`` over records that the viewer cannot read is tainted (fix
    round 3), so the one bit of fix round 1 is gone. The owner and a viewer
    of an open object with no hidden key get nothing."""
    taint = tainted_rules(scope, rules, hidden)
    out: set[str] = set()
    for rule in rules:
        if rule.name not in taint:
            continue
        if rule.kind == STATE_MACHINE:
            out.add(str(rule.field))
        else:
            out |= rule_reads(rule)
    for rule in readers:
        if rule.kind == ROLLUP and not scope.shows_all(rule.source_keys()):
            out |= set(rule.source_keys())
    return close_inputs(out, rules)
