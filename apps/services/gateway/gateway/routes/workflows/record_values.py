"""The values of the record that started a run, for a Studio write (WS-STU BRAIN-5d).

Row: ``project-docs/specs/ai_studio_rows/BRAIN-5.md``, slice 5d, task 6689. The
shape of a reference is ``engine/record_refs.py``. The approval and the write are
those of ``record_write.py`` and ``studio/invoke.py``, and this module only reads.

**One reader, two times.** :class:`RecordValues` reads the record at the card
(``invoke.plan_workflow_write``) and again in the transaction of the write
(``invoke._bind_workflow_write``). The digest of the card binds the values, so a
value that changed writes nothing. No value is stored outside the card.

**Whose rights.** The workflow owner reads the record: the package as the owner
runs it (``graph_records.running_app``), the row rules and the hidden keys
(``package_host.viewer.row_viewer``). The app, the list and the record come from
the config and the stored run row, never from the trigger payload.

**What never leaves.** :meth:`Source.refused` runs BEFORE the read of the record. A
key that is unknown, sensitive, secret-named, computed or hidden ends the run. So a
hidden value never reads as an empty one. An error names a field key and no value.

**A link to a CRM record** (5g, ``record_links.py``) copies its id. The CRM reader opens
its own sessions, so :meth:`RecordValues.prepare` asks it before each of the two reads.
:meth:`Found.refused_link` then compares what the read found with what is open.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from acb_common.db import bind_tenant, release_tenant
from acb_common.studio_rules import FORMULA, LOOKUP, ROLLUP
from gateway.routes.workflows import park, record_links
from gateway.routes.workflows.core import _tenant_session
from gateway.routes.workflows.engine import record_refs
from sqlalchemy import text

#: True for a type whose value copies as it is. Nothing converts, so a relation, a
#: file and each other type is refused: its value has a meaning in its own list
#: only. ``record_links.LINKS`` holds the one link that copies, and the ``types`` of
#: :func:`offer` never name it: two plain fields fit by type only, and a link also needs its
#: kind (``record_links.fits``), for the write and for the helper. A new type needs a decision
#: here, and the test of this file fails until it has one. A type with no entry never
#: copies.
COPIES: Mapping[str, bool] = {
    "text": True, "longText": True, "number": True, "money": True, "date": True,
    "datetime": True, "checkbox": True, "select": True, "multiSelect": True, "url": True,
    "email": True, "phone": True, "rating": True, "duration": True, "percent": True,
    "person": False, "relation": False, "file": False, "geo": False, "richText": False,
    "quantity": False, "barcode": False, "autonumber": False, "coded": False,
}
#: The events that leave a record to read. A deleted one has no values.
VALUE_EVENTS = frozenset({"studio.record.created", "studio.record.updated"})
#: The kinds of rule that compute a field, as ``StudioObject.computed`` takes them.
COMPUTING = (FORMULA, ROLLUP, LOOKUP)

NO_RECORD_VALUES = "no_record_values"
SOURCE_OTHER = "other_source"
SOURCE_CLOSED = "source_app_closed"
SOURCE_GONE = "source_record_gone"
SOURCE_FIELD = "source_field_refused"
OTHER_TYPE = "other_field_type"
OTHER_CURRENCY = "other_currency"
EMPTY_REQUIRED = "required_value_empty"
FIELD_INVALID = "field_invalid"
LINK_CLOSED = "link_closed"
LINK_NO_NAME = "link_no_name"
LINK_CHANGED = "link_changed"
TOO_MANY_LINKS = "too_many_links"

#: The sentences of the run history, for ``record_write.WORDS``.
WORDS: dict[str, str] = {
    NO_RECORD_VALUES: "This step takes values of the record that changed. Only a new record or "
                      "a changed record gives them.",
    SOURCE_OTHER: "The record that changed is not in the app and the list that this step takes "
                  "its values from.",
    SOURCE_CLOSED: "The owner of the workflow cannot read the app that the values come from now.",
    SOURCE_GONE: "The record that changed is gone, or the owner of the workflow may not open it.",
    SOURCE_FIELD: "A step may not take this field of the record: the app does not have it, "
                  "computes it, or keeps it from the card.",
    OTHER_TYPE: "The two fields do not hold the same kind of value that a step can copy, and a "
                "workflow converts no value.",
    OTHER_CURRENCY: "The record that this step changes holds another currency, and a workflow "
                    "converts no money.",
    EMPTY_REQUIRED: "The record has no value for a field that the app needs.",
    LINK_CLOSED: "A linked record is not found, or the owner of the workflow may not open it.",
    LINK_NO_NAME: "A linked record has no name that the card can show.",
    LINK_CHANGED: "The links of the record changed at the moment when this step read them.",
    TOO_MANY_LINKS: f"The step copies more than {record_links.LINKS_MAX} links.",
    "nothing_to_write": "Each value that this step takes is empty, so it changes nothing.",
}

_RUN_SQL = (
    "SELECT package_id::text AS package_id, record_id::text AS record_id, "
    "       trigger_payload ->> 'event_type' AS event_type "
    "  FROM workflow_runs WHERE id = CAST(:run AS uuid)"
)


def offer() -> dict[str, Any]:
    """What the picker of the editor needs to list only the fields that this module
    takes (BRAIN-5d-2): the types that copy, the events that give values, and the kinds
    of rule that compute a field. ``links`` holds the links that copy (BRAIN-5g-2), and an
    editor that does not know the key offers none. It is the offer and no check: each run asks again.
    Fence: ``recordValues.json``, which the tests of the gateway and the editor read."""
    return {"types": sorted(t for t, copies in COPIES.items() if copies),
            "events": sorted(VALUE_EVENTS), "computing": sorted(COMPUTING),
            "links": record_links.offer()}


@dataclass(frozen=True)
class Found:
    """What one read gives: the data of the write, and what the card says."""

    data: dict[str, Any]
    #: The label of the source field of each target key that takes a value.
    fields: dict[str, str]
    #: The target keys that the write leaves out, because the value is empty.
    empty: frozenset[str]
    app: str
    listing: str
    #: BRAIN-5g. The links of each target key that copies some, as ``<kind>:<id>``.
    links: dict[str, tuple[str, ...]] = field(default_factory=dict)
    #: The links that :meth:`RecordValues.prepare` asked for, and those that are open.
    asked: Collection[str] = ()
    opened: Mapping[str, record_links.Linked] = field(default_factory=dict)

    def refused_link(self) -> tuple[str, str] | None:
        """The code and the target key of the first link that may not be written, or
        None. One closed link refuses all links of the step."""
        for key, refs in self.links.items():
            if not set(refs) <= set(self.asked):
                return LINK_CHANGED, key
            if not set(refs) <= set(self.opened):
                return LINK_CLOSED, key
        return None


# ── The one reader of the owner ─────────────────────────────────────────────


async def _list_of(db: Any, app: Any, installed: bool, name: str) -> Any:
    """The list *name* of the app, with the fields that the owner has."""
    from gateway.studio import objects_store

    obj = await objects_store.get_object_by_name(db, name, package_id=app.id)
    if obj is None or (installed and obj.name not in app.object_names):
        raise park.ParkRefused(SOURCE_OTHER)
    return app.project(obj) if installed else obj


@dataclass(frozen=True)
class Source:
    """One list of one app, as the owner of a workflow reads it. The values of
    5d and the condition of 5f (``record_condition.py``) share it. Make one
    with :func:`open_source` only."""

    app: Any
    #: True for an app that the owner reads through an install.
    installed: bool
    obj: Any
    viewer: Any

    async def refused(self, db: Any, keys: Iterable[str]) -> list[str]:
        """The *keys* that the owner, or a card, may not show, in their order:
        unknown, sensitive, secret-named, computed or hidden. The owner of the
        app gets the same answer. It reads no record."""
        from gateway.routes.workflows.record_write import _must_hide
        from gateway.studio import objects_store

        fields = {f.key: f for f in self.obj.fields}
        hidden = await objects_store.query_hidden_keys(
            db, package_id=self.app.id, object_id=self.obj.id, viewer=self.viewer)
        return [key for key in keys
                if (key not in fields or _must_hide(fields[key], key) or key in self.obj.computed
                    or hidden is None or key in hidden)]

    async def refuse(self, db: Any, keys: Iterable[str]) -> None:
        """Raise for the first key of :meth:`refused`."""
        for key in await self.refused(db, keys):
            raise park.ParkRefused(SOURCE_FIELD, key)

    async def record(self, db: Any, record_id: str, keys: Collection[str]) -> Any:
        """The record as the owner reads it. ⚠️ Ask :meth:`refused` for each of
        *keys* first, so a hidden value never reads as an empty one."""
        from gateway.studio import objects_store

        record = await objects_store.get_record(
            db, self.obj.id, record_id, package_id=self.app.id, viewer=self.viewer)
        if record is None:
            raise park.ParkRefused(SOURCE_GONE)
        if not set(keys) <= set(record.data):
            # An absent value is empty, and not a value that a new level or a new
            # rule hides since the first check. So both are read again.
            again = replace(self, obj=await _list_of(
                db, self.app, self.installed, self.obj.name))
            await again.refuse(db, keys)
        return record

    async def changes(
        self, db: Any, record_id: str, keys: Collection[str], change_id: int,
    ) -> tuple[Any | None, tuple[Any, ...] | None]:
        """The history row *change_id* of the record and the later rows, with *keys*
        only, as the owner reads them. The first is None when the owner reads no such
        row. The second is None when one page does not hold all of them, so nobody can
        say what came later. ⚠️ Ask :meth:`refused` for each of *keys* first."""
        from acb_common.paging import PAGE_MAX
        from gateway.studio import objects_store

        page = await objects_store.list_record_changes(
            db, self.obj.id, record_id, package_id=self.app.id, viewer=self.viewer,
            limit=PAGE_MAX, after=change_id - 1, only=keys)
        # The page starts at the first row that changed one of the keys. So a row
        # with another id is a later change, and it has an event of its own.
        if page is None or not page.changes or page.changes[0].id != change_id:
            return None, ()
        return page.changes[0], page.changes[1:] if page.next is None else None


async def open_source(
    db: Any, *, member: str, org: str, package_id: str, listing: str,
    record_id: str | None = None,
) -> Source:
    """The list *listing* of the app *package_id*, as *member* runs it now, or
    :class:`park.ParkRefused`. With *record_id*, that record is in the list."""
    from gateway.package_host.viewer import row_viewer
    from gateway.studio import objects_store
    from gateway.studio.graph_records import running_app
    from gateway.studio.search import _reads_declared

    reached = await running_app(db, member, org, package_id)
    if reached is None:
        raise park.ParkRefused(SOURCE_CLOSED)
    app, installed = reached
    obj = await _list_of(db, app, installed, listing)
    if installed and not _reads_declared(app.manifest, obj.name):
        # The app shows this list to no viewer, so a step reads none of it.
        raise park.ParkRefused(SOURCE_CLOSED)
    if record_id is not None:
        for place in await objects_store.record_places(db, [record_id]):
            if place.object_id != obj.id:
                raise park.ParkRefused(SOURCE_OTHER)
    return Source(app, installed, obj, row_viewer(member, app, org))


def of(config: Any, *, org: str, run_id: str, member: str) -> RecordValues | None:
    """The reader of the step *config*, or None for a step of fixed values. The
    caller asked ``record_refs.problem`` first."""
    if not record_refs.references(config):
        return None
    return RecordValues(config, org=org, run_id=run_id, member=member)


async def prepared(config: Any, *, org: str, run_id: str, member: str) -> RecordValues | None:
    """:func:`of`, with the links of the step opened. ⚠️ The caller holds no session."""
    values = of(config, org=org, run_id=run_id, member=member)
    if values is not None:
        await values.prepare()
    return values


class RecordValues:
    """The ``resolve`` seam of ``invoke``: ``await values(db, target list)`` gives
    the data of the write, or raises :class:`park.ParkRefused`. It resolves one
    time, so a ``{{`` inside a value stays text.

    ⚠️ BRAIN-5g: call :meth:`prepare` first, and ask ``found.refused_link()`` before
    the card and before the write. The write asks it after the digest, so a record
    that got another customer says that a value changed."""

    def __init__(self, config: dict[str, Any], *, org: str, run_id: str, member: str) -> None:
        self._config = config
        self._refs = record_refs.references(config)
        self._org, self._run_id, self._member = org, run_id, member
        #: The last read, for the card.
        self.found: Found | None = None
        self._asked: frozenset[str] = frozenset()
        self._opened: dict[str, record_links.Linked] = {}

    async def prepare(self) -> None:
        """BRAIN-5g. Open the links that the step copies, as the owner. The caller
        holds no session. A step with no link reads its source one time more.

        A fault raises. A refusal opens nothing and says nothing: the read of the card
        or of the write meets it again, and it gives the reason."""
        self._asked, self._opened = frozenset(), {}
        token = bind_tenant(self._org)
        try:
            refs = await self._links()
        finally:
            release_tenant(token)
        self._opened = await record_links.open_links(refs, member=self._member, org=self._org)
        self._asked = frozenset(refs)

    async def _links(self) -> list[str]:
        """The links that the step would copy now, after each check of the source
        field, of the target field and of the action."""
        from acb_common.studio_access import AccessChanged
        from gateway.routes.studio import invoke
        from gateway.studio import objects_store

        found: list[Found] = []
        try:
            async with _tenant_session(self._org) as db:
                app, obj, values = await self._read(db)
                used = set(self._refs.values())
                if not any(record_links.link_kind(f) for f in obj.fields if f.key in used):
                    return []

                async def fit(session: Any, target: str) -> dict[str, Any]:
                    found.append(await self._fit(session, target, app, obj, values))
                    return found[-1].data

                plan = await invoke.plan_workflow_write(
                    db, member=self._member, package_id=self._config.get("package_id"),
                    action=self._config.get("action"), data=self._config.get("data"),
                    record_id=self._config.get("record_id"), resolve=fit)
        except objects_store.StoreBusy:
            raise park.ParkRefused("store_busy") from None
        except (park.ParkRefused, invoke.WorkflowPlanRefused, AccessChanged,
                objects_store.ObjectStoreError):
            return []
        return [] if plan is None else [r for one in found for refs in one.links.values()
                                        for r in refs]

    async def __call__(self, db: Any, target: str) -> dict[str, Any]:
        from acb_common.studio_access import AccessChanged
        from gateway.studio import objects_store

        self.found = None
        try:
            app, obj, values = await self._read(db)
            self.found = await self._fit(db, target, app, obj, values)
        except objects_store.StoreBusy:
            raise park.ParkRefused("store_busy") from None
        except (AccessChanged, objects_store.ObjectStoreError):
            raise park.ParkRefused(SOURCE_CLOSED) from None
        return self.found.data

    async def _read(self, db: Any) -> tuple[Any, Any, dict[str, Any]]:
        """The app, the list and the values of the record, as the owner reads them."""
        source = record_refs.source_of(self._config)
        run = (await db.execute(text(_RUN_SQL), {"run": self._run_id})).fetchone()
        if run is None or run.event_type not in VALUE_EVENTS or run.record_id is None:
            raise park.ParkRefused(NO_RECORD_VALUES)
        if source is None or run.package_id != source[0]:
            raise park.ParkRefused(SOURCE_OTHER)
        found = await open_source(db, member=self._member, org=self._org, package_id=source[0],
                                  listing=source[1], record_id=run.record_id)
        keys = list(self._refs.values())
        await found.refuse(db, keys)
        record = await found.record(db, run.record_id, keys)
        return found.app, found.obj, record.data

    async def _fit(
        self, db: Any, target: str, app: Any, obj: Any, values: dict[str, Any],
    ) -> Found:
        """The data of the write. An empty value leaves its key out. The card then
        runs the check of the target field on each value (``record_write._said``),
        as it does for a fixed one."""
        from acb_common.studio_fields import is_blank
        from gateway.studio import objects_store

        into = await objects_store.get_object_by_name(
            db, target, package_id=str(self._config.get("package_id")))
        if into is None:
            raise park.ParkRefused("object_missing")
        have = {f.key: f for f in obj.fields}
        want = {f.key: f for f in into.fields}
        data = dict(self._config["data"])
        empty: set[str] = set()
        links: dict[str, tuple[str, ...]] = {}
        for key, source_key in self._refs.items():
            field, source = want.get(key), have[source_key]
            if field is None:
                raise park.ParkRefused(FIELD_INVALID, key)
            link = record_links.fits(field, source)
            if not link and (not COPIES.get(field.type, False) or field.type != source.type
                             or field.many != source.many):
                raise park.ParkRefused(OTHER_TYPE, key)
            if link:
                # Before the CRM is asked. The card says the same for a plain value.
                _refuse_closed_target(into, field)
            value = values.get(source_key)
            if is_blank(value):
                if field.required:
                    raise park.ParkRefused(EMPTY_REQUIRED, key)
                del data[key]
                empty.add(key)
                continue
            data[key] = value
            if link:
                links[key] = record_links.refs_of(field, value)
                if sum(map(len, links.values())) > record_links.LINKS_MAX:
                    raise park.ParkRefused(TOO_MANY_LINKS, key)
        await self._refuse_other_currency(db, into, data)
        return Found(
            data=data, empty=frozenset(empty), app=str(app.name or ""),
            fields={k: str(have[s].label or s) for k, s in self._refs.items()},
            listing=str(obj.label or obj.name),
            links=links, asked=self._asked, opened=self._opened)

    async def _refuse_other_currency(self, db: Any, into: Any, data: dict[str, Any]) -> None:
        """A money value holds its own currency, and a money field names none. So a
        copy converts nothing. An update refuses to change the currency that the
        record holds now."""
        from gateway.package_host.viewer import row_viewer
        from gateway.studio import objects_store

        money = [f.key for f in into.fields if f.type == "money" and f.key in self._refs
                 and f.key in data]
        record_id = self._config.get("record_id")
        if not money or record_id is None:
            return
        now = await objects_store.get_record(
            db, into.id, str(record_id), package_id=str(self._config.get("package_id")),
            viewer=row_viewer(self._member, None, self._org))
        for key in money:
            if now is not None and _currencies(now.data.get(key)) - _currencies(data[key]):
                raise park.ParkRefused(OTHER_CURRENCY, key)


def _refuse_closed_target(into: Any, field: Any) -> None:
    """Raise for a target field that a card hides or that the app computes."""
    from gateway.routes.workflows import record_write

    if record_write._must_hide(field, field.key):
        raise park.ParkRefused(record_write.CANNOT_SHOW, field.key)
    if field.key in into.computed:
        raise park.ParkRefused(record_write.COMPUTED, field.key)


def _currencies(value: Any) -> set[str]:
    items = value if isinstance(value, list) else [value]
    return {str(v["currency"]) for v in items if isinstance(v, dict) and "currency" in v}
