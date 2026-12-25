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

**What never leaves.** :meth:`RecordValues._refuse_fields` runs BEFORE the read. A
key that is unknown, sensitive, secret-named, computed or hidden ends the run. So a
hidden value never reads as an empty one. An error names a field key and no value.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from acb_common.studio_rules import FORMULA, LOOKUP, ROLLUP
from gateway.routes.workflows import park
from gateway.routes.workflows.engine import record_refs
from sqlalchemy import text

#: True for a type whose value copies as it is. Nothing converts, so a relation, a
#: file and each other type is refused: its value has a meaning in its own list
#: only. A new type needs a decision here, and the test of this file fails until it
#: has one. A type with no entry never copies.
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
    "nothing_to_write": "Each value that this step takes is empty, so it changes nothing.",
}

_RUN_SQL = (
    "SELECT package_id::text AS package_id, record_id::text AS record_id, "
    "       trigger_payload ->> 'event_type' AS event_type "
    "  FROM workflow_runs WHERE id = CAST(:run AS uuid)"
)


def offer() -> dict[str, list[str]]:
    """What the picker of the editor needs to list only the fields that this module
    takes (BRAIN-5d-2): the types that copy, the events that give values, and the kinds
    of rule that compute a field. It is the offer and no check: each run asks again.
    Fence: ``recordValues.json``, which the tests of the gateway and the editor read."""
    return {"types": sorted(t for t, copies in COPIES.items() if copies),
            "events": sorted(VALUE_EVENTS), "computing": sorted(COMPUTING)}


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


def of(config: Any, *, org: str, run_id: str, member: str) -> RecordValues | None:
    """The reader of the step *config*, or None for a step of fixed values. The
    caller asked ``record_refs.problem`` first."""
    if not record_refs.references(config):
        return None
    return RecordValues(config, org=org, run_id=run_id, member=member)


class RecordValues:
    """The ``resolve`` seam of ``invoke``: ``await values(db, target list)`` gives
    the data of the write, or raises :class:`park.ParkRefused`. It resolves one
    time, so a ``{{`` inside a value stays text."""

    def __init__(self, config: dict[str, Any], *, org: str, run_id: str, member: str) -> None:
        self._config = config
        self._refs = record_refs.references(config)
        self._org, self._run_id, self._member = org, run_id, member
        #: The last read, for the card.
        self.found: Found | None = None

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
        from gateway.package_host.viewer import row_viewer
        from gateway.studio import objects_store
        from gateway.studio.graph_records import running_app
        from gateway.studio.search import _reads_declared

        source = record_refs.source_of(self._config)
        run = (await db.execute(text(_RUN_SQL), {"run": self._run_id})).fetchone()
        if run is None or run.event_type not in VALUE_EVENTS or run.record_id is None:
            raise park.ParkRefused(NO_RECORD_VALUES)
        if source is None or run.package_id != source[0]:
            raise park.ParkRefused(SOURCE_OTHER)
        reached = await running_app(db, self._member, self._org, source[0])
        if reached is None:
            raise park.ParkRefused(SOURCE_CLOSED)
        app, installed = reached
        obj = await self._listing(db, app, installed, source[1])
        if installed and not _reads_declared(app.manifest, obj.name):
            # The app shows this list to no viewer, so a step reads none of it.
            raise park.ParkRefused(SOURCE_CLOSED)
        for place in await objects_store.record_places(db, [run.record_id]):
            if place.object_id != obj.id:
                raise park.ParkRefused(SOURCE_OTHER)
        viewer = row_viewer(self._member, app, self._org)
        await self._refuse_fields(db, app.id, obj, viewer)
        record = await objects_store.get_record(
            db, obj.id, run.record_id, package_id=app.id, viewer=viewer)
        if record is None:
            raise park.ParkRefused(SOURCE_GONE)
        if not set(self._refs.values()) <= set(record.data):
            # An absent value is empty, and not a value that a new level or a new
            # rule hides since the first check. So both are read again.
            await self._refuse_fields(
                db, app.id, await self._listing(db, app, installed, source[1]), viewer)
        return app, obj, record.data

    async def _listing(self, db: Any, app: Any, installed: bool, name: str) -> Any:
        """The list *name* of the source app, with the fields that the owner has."""
        from gateway.studio import objects_store

        obj = await objects_store.get_object_by_name(db, name, package_id=app.id)
        if obj is None or (installed and obj.name not in app.object_names):
            raise park.ParkRefused(SOURCE_OTHER)
        return app.project(obj) if installed else obj

    async def _refuse_fields(self, db: Any, package_id: str, obj: Any, viewer: Any) -> None:
        """Refuse each source key that the owner, or a card, may not show."""
        from gateway.routes.workflows.record_write import _must_hide
        from gateway.studio import objects_store

        fields = {f.key: f for f in obj.fields}
        hidden = await objects_store.query_hidden_keys(
            db, package_id=package_id, object_id=obj.id, viewer=viewer)
        for key in self._refs.values():
            if (key not in fields or _must_hide(fields[key], key) or key in obj.computed
                    or hidden is None or key in hidden):
                raise park.ParkRefused(SOURCE_FIELD, key)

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
        for key, source_key in self._refs.items():
            field, source = want.get(key), have[source_key]
            if field is None:
                raise park.ParkRefused(FIELD_INVALID, key)
            if (not COPIES.get(field.type, False) or field.type != source.type
                    or field.many != source.many):
                raise park.ParkRefused(OTHER_TYPE, key)
            value = values.get(source_key)
            if is_blank(value):
                if field.required:
                    raise park.ParkRefused(EMPTY_REQUIRED, key)
                del data[key]
                empty.add(key)
                continue
            data[key] = value
        await self._refuse_other_currency(db, into, data)
        return Found(
            data=data, empty=frozenset(empty), app=str(app.name or ""),
            fields={k: str(have[s].label or s) for k, s in self._refs.items()},
            listing=str(obj.label or obj.name))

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


def _currencies(value: Any) -> set[str]:
    items = value if isinstance(value, list) else [value]
    return {str(v["currency"]) for v in items if isinstance(v, dict) and "currency" in v}
