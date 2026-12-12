"""CRM · the bulk edit: one change of many records (CRX-2, slice 6c).

Spec: ``project-docs/specs/crm_complete.md`` §12 6c.

    GET    /crm/bulk/fields/{entity}   the fields that a bulk edit can change
    POST   /crm/bulk?entity=&<list>    freeze the records, and count → a draft
    GET    /crm/bulk/{id}              one bulk edit, and what it left out
    DELETE /crm/bulk/{id}              remove a draft
    POST   /crm/bulk/{id}/start        start it, or go on after a stop
    POST   /crm/bulk/{id}/stop         end it, and keep what it changed
    POST   /crm/bulk/{id}/undo         put the old values back

**One mechanism with the import (6a).** A bulk edit is a row of
``crm_import_runs`` with ``kind = 'bulk'`` (migration 726), and each record is a
row of ``crm_import_rows``. So the batches of 200, the job that goes on after a
restart, the turn with an import, the one Change history row and its Undo are the
ones of ``imports.py``. This module owns the freeze, the count and the write of
one record.

**The ids freeze at the start.** The POST takes the ids that the admin ticked, or
the query string of the list on the screen. The second one runs through
``records.list_query``, the ONE list builder, and the answer is stored as ids. So
a record that enters the filter later does not change, and one that leaves it
does. The count on the screen is the count of the run.

**One write path.** Each record goes through ``records.patch_record``, with its
rules. A record that it refuses is counted and named. A stage, a status and a
pipeline are no field here, because a move of one is the funnel.

**Quiet.** ``patch_record`` sends nothing for a field, so a new owner gets no
message for the batch, and the screen says so.

**The gates.** The CRM router, then ``flags.require_crm_bulk_edit`` (404 off
``CRM_BULK_EDIT_ORGS``), then the CRM admin (403). A Mirror CRM gets 409. The org
is the bound session, never a key of the request (R5).

Fence: ``tests/unit/test_crm_bulk_edit_r8.py``.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from types import SimpleNamespace
from typing import Any, Literal

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger
from fastapi import Depends, HTTPException, Query, Request, Response
from gateway.routes.crm import change_log, flags, imports, records, tags
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.core import (
    ENTITIES,
    Entity,
    _tenant_session,
    actor,
    coerce_write_values,
    from_jsonb,
    load_row,
    refuse_in_mirror_mode,
    router,
    row_to_dict,
    savepoint,
    wire,
)
from gateway.routes.crm.field_studio import custom_for_patch
from gateway.routes.crm.fields import FieldDef, read_layout
from gateway.routes.crm.import_plan import CUSTOM
from gateway.routes.crm.imports import BULK
from gateway.routes.crm.own_modules import _read_body
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

_log = get_logger("crm.bulk_edit")

#: The most records of one run, as the rows of an import.
MAX_RECORDS = 10_000
#: The most records that a person ticks one at a time. The body cap holds them.
MAX_TICKED = 1_000

#: The fixed fields that one value can fill on many records. A name, an email and
#: a phone are of one record. A stage, a status, a pipeline and a lost reason move
#: the funnel, so they are not here.
FIELDS: dict[str, tuple[str, ...]] = {
    "leads": ("owner_email", "lead_source", "organization_name", "industry",
              "no_of_employees", "annual_revenue", "description"),
    "deals": ("owner_email", "expected_close_date", "probability", "next_step", "description"),
    "contacts": ("owner_email", "title", "description"),
    "organizations": ("owner_email", "industry", "no_of_employees", "annual_revenue",
                      "description"),
}
#: The name of a record, as its list shows it.
_NAMES = {
    "leads": "lead_name", "deals": "name", "organizations": "name",
    "contacts": "concat_ws(' ', NULLIF(btrim(first_name), ''), NULLIF(btrim(last_name), ''))",
}
#: The two changes of a tag (CRX 6e). The value is the id of the tag.
TAG_ADD = tags.KEY + ".add"
TAG_DROP = tags.KEY + ".drop"
_ADMIN = [Depends(flags.require_crm_bulk_edit), require_permission(ADMIN_PERMISSION)]
_MIRROR = "Your CRM shows a copy of Zoho. Change the records in Zoho."
_GONE = "This record was deleted."
_SAVE_FAILED = "The CRM could not save this value."

_INSERT_RUN_SQL = (
    "INSERT INTO crm_import_runs (organization_id, id, kind, entity, file_name, file_sha, "
    "headers, mapping, total, counts, created_by) VALUES (CAST(:org AS uuid), "
    "CAST(:id AS uuid), 'bulk', :entity, :title, '', '[]'::jsonb, CAST(:change AS jsonb), "
    ":total, CAST(:counts AS jsonb), :who)"
)
_START_SQL = (
    "UPDATE crm_import_runs SET state = 'running', started_at = now(), beat_at = now(), "
    "counts = NULL, created_by = :who WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"
)
_GO_ON_SQL = (
    "UPDATE crm_import_runs SET beat_at = now(), created_by = :who "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"
)
_LEFT_SQL = (
    "SELECT cells->>'name' AS name, note, count(*) OVER () AS total FROM crm_import_rows "
    "WHERE organization_id = CAST(:org AS uuid) AND run_id = CAST(:id AS uuid) "
    f"AND outcome = 'bad' ORDER BY n LIMIT {imports.LISTED}"
)


# ── The wire ────────────────────────────────────────────────────────────────


class BulkFields(BaseModel):
    fields: list[FieldDef]


class BulkIn(BaseModel):
    """The body of ``POST /crm/bulk``."""

    model_config = ConfigDict(extra="forbid")

    #: The records that the admin ticked. None: each record of the list query.
    ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=MAX_TICKED)
    field: str = Field(min_length=1, max_length=100)
    value: Any


class LeftOut(BaseModel):
    name: str
    why: str


class BulkOut(BaseModel):
    id: str
    entity: str
    #: What it does, such as "Owner set to Asha Rao".
    title: str
    state: Literal["draft", "running", "done", "undone"]
    paused: bool = False
    total: int
    done: int
    #: A draft: ``change``, ``same`` and ``gone``. After the end: ``changed``,
    #: ``skipped`` (it held the value) and ``bad``. After an Undo: ``back``,
    #: ``kept`` and ``gone``.
    counts: dict[str, int]
    change_id: str | None = None
    can_undo: bool = False
    #: The records that a rule refused, the first ones.
    left_out: list[LeftOut] = Field(default_factory=list)


async def _out(db: Any, run: Any) -> BulkOut:
    base = imports._out(run)
    left = [] if run.state in ("draft", "undone") else (await db.execute(
        text(_LEFT_SQL), {"org": imports._org(), "id": base.id})).fetchall()
    counts = dict(base.counts)
    if run.state == "running" and left:
        counts["bad"] = left[0].total
    return BulkOut(
        id=base.id, entity=base.entity, title=base.file_name, state=base.state,
        paused=base.paused, total=base.total, done=base.done, counts=counts,
        change_id=base.change_id,
        can_undo=base.can_undo and base.counts.get("changed", 0) > 0,
        left_out=[LeftOut(name=r.name or "A record", why=r.note or "") for r in left])


async def _run(db: Any, run_id: str, *, lock: bool = False) -> Any:
    return await imports._run(db, run_id, lock=lock, kind=BULK)


# ── The change ──────────────────────────────────────────────────────────────


async def _field_defs(db: Any, slug: str) -> list[FieldDef]:
    """The fields that a bulk edit of *slug* can change, the owner first."""
    out: dict[str, FieldDef] = {}
    for f in (await read_layout(db, slug)).fields:
        if f.retired:
            continue
        if not f.is_system:
            out[CUSTOM + f.key] = f.model_copy(update={"key": CUSTOM + f.key})
        elif f.key in FIELDS[slug]:
            out[f.key] = f
    order = {key: n for n, key in enumerate(FIELDS[slug])}
    found = sorted(out.values(), key=lambda f: order.get(f.key, len(order)))
    named = await tags.read_tags(db) if flags.tags_allowed(imports._org()) else []
    if named:
        options = [{"value": t.id, "label": t.name} for t in named]
        found += [FieldDef(key=key, label=label, type="select", position=0, visible=True,
                           source="native", options=options)
                  for key, label in ((TAG_ADD, "Add a tag"), (TAG_DROP, "Remove a tag"))]
    return found


def _payload(entity: Entity, key: str, value: Any) -> BaseModel:
    """The PATCH body of one record."""
    if key.startswith(CUSTOM):
        return entity.payload(custom={key.removeprefix(CUSTOM): value})
    return entity.payload(**{key: value})


async def _member(db: Any, email: Any) -> tuple[str, str]:
    """``(email, name)`` of an active member, or 422. Only a member owns a record."""
    row = (await db.execute(text(
        "SELECT lower(email) AS email, display_name AS name FROM app_user "
        f"WHERE lower(email) = :email AND {records.ACTIVE_MEMBER_RULE}"),
        {"email": str(email or "").strip().lower()})).first()
    if row is None:
        raise imports._refuse(422, "owner", "Pick an owner who is a member of your company.")
    return row.email, (row.name or "").strip() or row.email


async def held_back(db: Any, run: Any) -> str | None:
    """``owner`` when the run gives records to a person who is no member now."""
    change = from_jsonb(run.mapping)
    if change["field"] == "owner_email":
        try:
            await _member(db, change["value"])
        except HTTPException:
            return "owner"
    return None


async def is_admin(org: str, email: str) -> bool:
    """True while the admin of a run still is one. A batch runs with no request,
    so nothing else asks. A read fault raises, and the run pauses."""
    from acb_auth.access import resolve_access_in_org

    access = await resolve_access_in_org(email, org, strict=True)
    return bool(access.is_active and access.has(ADMIN_PERMISSION))


def _words(field: FieldDef, value: Any) -> str:
    """The value as a person reads it."""
    labels = {str(o.get("value")): str(o.get("label") or o.get("value"))
              for o in field.options or [] if isinstance(o, dict)}
    if isinstance(value, dict):
        return str(value.get("name") or value.get("id") or "")
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, list):
        return ", ".join(labels.get(str(v), str(v)) for v in value)
    return labels.get(str(value), str(value))


async def _checked(db: Any, entity: Entity, body: BulkIn) -> tuple[dict[str, Any], str]:
    """``({"field", "value"}, title)`` of one change, or 422 with the reason."""
    field = next((f for f in await _field_defs(db, entity.slug) if f.key == body.field), None)
    if field is None:
        raise imports._refuse(422, "field", "A bulk edit cannot change this field.")
    value = body.value
    if value is None or value == "" or value == []:
        raise imports._refuse(422, "value", f"Give a value for {field.label}.")
    said = None
    records.refuse_nul_tree(value)
    if field.key in (TAG_ADD, TAG_DROP):
        tag = await tags.live(db, value)
        if tag is None:
            raise imports._refuse(422, "value", "Pick one of your tags.")
        act = "added" if field.key == TAG_ADD else "removed"
        return {"field": field.key, "value": str(tag.id)}, f"Tag {tag.name} {act}"
    if field.key == "owner_email":
        value, said = await _member(db, value)
    elif field.key.startswith(CUSTOM):
        key = field.key.removeprefix(CUSTOM)
        put, _ = await custom_for_patch(db, entity.slug, {key: value}, {})
        if key not in put:
            raise imports._refuse(422, "value", f"Give a value for {field.label}.")
        value = put[key]
    else:
        try:
            value = getattr(_payload(entity, field.key, value), field.key)
        except ValidationError:
            raise imports._refuse(
                422, "value", f"This value does not fit {field.label}.") from None
        coerce_write_values({field.key: value})
    words = " ".join((said or _words(field, value)).split())
    title = f"{field.label} set to {words}"
    return {"field": field.key, "value": value}, title if len(title) <= 200 else title[:199] + "…"


def _holds(key: str, stored: Any, value: Any) -> bool:
    """True when the record holds the value already, so nothing changes."""
    if key in (TAG_ADD, TAG_DROP):
        return bool(stored) == (key == TAG_ADD)
    if key == "owner_email":
        return str(stored or "").strip().lower() == value
    return wire(stored) == value


# ── The freeze ──────────────────────────────────────────────────────────────


async def _freeze(db: Any, entity: Entity, body: BulkIn, params: records.ListParams,
                  user: UserContext, change: Mapping[str, Any],
                  ) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """The records of the run, and what it would do to them now."""
    key, args = change["field"], {"bulk_limit": MAX_RECORDS + 1}
    if body.ids is not None:
        where = " WHERE id = ANY(CAST(:bulk_ids AS uuid[]))"
        args["bulk_ids"] = sorted({str(i) for i in body.ids})
    else:
        query = await records.list_query(db, entity, params, user)
        where = query.where
        args.update(query.params)
    custom = key.removeprefix(CUSTOM) if key.startswith(CUSTOM) else None
    held = "custom" if custom else key
    if key in (TAG_ADD, TAG_DROP):
        held = ("EXISTS (SELECT 1 FROM crm_record_tags r WHERE r.organization_id = "
                "CAST(:bulk_org AS uuid) AND r.entity = :bulk_entity "
                f"AND r.tag_id = CAST(:bulk_tag AS uuid) AND r.record_id = {entity.table}.id)")
        args.update(bulk_org=imports._org(), bulk_entity=entity.slug, bulk_tag=change["value"])
    found = (await db.execute(text(
        f"SELECT id, {_NAMES[entity.slug]} AS bulk_name, {held} AS bulk_held "
        f"FROM {entity.table}{where} ORDER BY id LIMIT :bulk_limit"), args)).fetchall()
    if len(found) > MAX_RECORDS:
        raise imports._refuse(422, "too_many", (
            f"This filter holds more than {MAX_RECORDS:,} records. Make it smaller first."))
    counts = {"change": 0, "same": 0, "gone": 0}
    rows = []
    for r in found:
        stored = (from_jsonb(r.bulk_held) or {}).get(custom) if custom else r.bulk_held
        counts["same" if _holds(key, stored, change["value"]) else "change"] += 1
        rows.append({"id": str(r.id), "name": str(r.bulk_name or "")[:200]})
    # A ticked record that is gone, or that this company never had, stays in the
    # run, and the run names it. It is never left out in silence.
    here = {r["id"] for r in rows}
    gone = [i for i in args.get("bulk_ids", []) if i not in here]
    counts["gone"] = len(gone)
    return [*rows, *({"id": i, "name": ""} for i in gone)], counts


class _Tried(Exception):
    """The trial of one record ends, and its savepoint goes back."""


async def _try_one(db: Any, entity: Entity, rows: Sequence[Mapping[str, Any]],
                   change: Mapping[str, Any], user: UserContext) -> None:
    """Write one record and take it back. A value that the database refuses is a
    422 now, and not ten thousand refusals later. A tag has no value to refuse."""
    if change["field"] in (TAG_ADD, TAG_DROP):
        return
    try:
        async with savepoint(db):
            await records.patch_record(
                entity, rows[0]["id"], _payload(entity, change["field"], change["value"]),
                user, within=db)
            raise _Tried
    except _Tried:
        return
    except DBAPIError as exc:
        raise imports._refuse(422, "value", _SAVE_FAILED) from exc
    except HTTPException as exc:
        # A refusal of this one record only is the business of the run.
        if exc.status_code == 422:
            raise


# ── The write ───────────────────────────────────────────────────────────────


async def _write_one(db: Any, entity: Entity, rid: str, change: Mapping[str, Any],
                     user: Any) -> tuple[str, str | None, list[dict[str, Any]] | None]:
    """``(outcome, note, writes)`` of one record."""
    key, value = change["field"], change["value"]
    record = await load_row(db, entity.table, rid, lock=True)
    if record is None:
        return "bad", _GONE, None
    if key in (TAG_ADD, TAG_DROP):
        return await _tag_one(db, entity, record, key, value)
    old = row_to_dict(record, entity.model)
    custom = key.removeprefix(CUSTOM) if key.startswith(CUSTOM) else None
    if _holds(key, old["custom"].get(custom) if custom else old.get(key), value):
        return "skipped", None, None
    new = await records.patch_record(
        entity, rid, _payload(entity, key, value), user, within=db)
    # A lead can take its name from its company, so the diff reads each column.
    # A key that the answer leaves out when it is None (``owner_reason``, CRX 10b)
    # reads as None.
    moved = [k for k in old if k not in ("custom", "updated_at") and old[k] != new.get(k)]
    return "changed", None, [{
        "e": entity.slug, "id": rid, "a": "changed", "at": new["updated_at"],
        "was": old["updated_at"], "before": {k: old[k] for k in moved},
        "after": {k: new.get(k) for k in moved},
        "custom_before": {k: old["custom"][k] for k in [custom] if k in old["custom"]},
        "custom_after": {custom: new["custom"][custom]} if custom else {},
    }]


async def _tag_one(db: Any, entity: Entity, record: Any, key: str, tag: str,
                   ) -> tuple[str, str | None, list[dict[str, Any]] | None]:
    """The tag change of one record, which the caller holds."""
    rid = str(record.id)
    if key == TAG_ADD:
        if await tags.live(db, tag, hold=True) is None:
            return "bad", "The tag was deleted.", None
        done = await tags.put(db, entity.slug, rid, tag)
        if done == "full":
            return "bad", f"It has {tags.MAX_ON_RECORD} tags, which is the most.", None
        changed = done == "put"
    else:
        changed = bool(await tags.take_off(db, entity.slug, [rid], tag))
    if not changed:
        return "skipped", None, None
    return "changed", None, [{"e": entity.slug, "id": rid, "tag": tag,
                              "a": "tagged" if key == TAG_ADD else "untagged",
                              "at": wire(record.updated_at)}]


def _why(exc: HTTPException) -> str:
    detail = exc.detail
    said = detail.get("message") if isinstance(detail, dict) else detail
    return str(said or _SAVE_FAILED)


async def write_rows(db: Any, run: Any, found: Sequence[Any]) -> list[dict[str, Any]]:
    """The outcome of each row of one batch. ``imports.write_batch`` holds the lock
    of the run and the turn, checks the flag and the mode, and saves the answer."""
    entity, change = ENTITIES[run.entity], from_jsonb(run.mapping)
    user = SimpleNamespace(email=run.created_by)
    saved = []
    for r in found:
        outcome, note, writes = "bad", _SAVE_FAILED, None
        try:
            async with savepoint(db):
                outcome, note, writes = await _write_one(
                    db, entity, from_jsonb(r.cells)["id"], change, user)
        except HTTPException as exc:  # one record never loses the batch
            note = _why(exc)
        except Exception as exc:
            _log.warning("crm.bulk_edit.row_failed", run_id=str(run.id), row=r.n,
                         error_class=type(exc).__name__)
        saved.append({"n": r.n, "o": outcome, "t": note, "w": writes})
    return saved


# ── The routes ──────────────────────────────────────────────────────────────


def _entity(slug: str) -> Entity:
    if slug not in FIELDS:
        raise imports._refuse(422, "entity", "Pick leads, deals, people or companies.")
    return ENTITIES[slug]


async def _no_mirror(db: Any) -> None:
    await refuse_in_mirror_mode(db, "mirror_mode_bulk", _MIRROR)


@router.get("/bulk/fields/{entity}", response_model=BulkFields, dependencies=_ADMIN)
async def bulk_fields(
    entity: str, _user: UserContext = Depends(get_current_user),
) -> BulkFields:
    slug = _entity(entity).slug
    async with _tenant_session() as db:
        await _no_mirror(db)
        return BulkFields(fields=await _field_defs(db, slug))


@router.post("/bulk", status_code=201, response_model=BulkOut, dependencies=_ADMIN)
async def make_bulk(
    request: Request, entity: str = Query(...),
    params: records.ListParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> BulkOut:
    """Freeze the records and count them. It changes no record."""
    target = _entity(entity)
    body = await _read_body(request, BulkIn)
    org, run_id = imports._org(), str(uuid.uuid4())
    async with _tenant_session() as db:
        await _no_mirror(db)
        change, title = await _checked(db, target, body)
        rows, counts = await _freeze(db, target, body, params, user, change)
        if not rows:
            raise imports._refuse(422, "none", "This filter holds no records now.")
        await _try_one(db, target, rows, change, user)
        await db.execute(text(_INSERT_RUN_SQL), {
            "org": org, "id": run_id, "entity": target.slug, "title": title,
            "change": json.dumps(change), "total": len(rows), "counts": json.dumps(counts),
            "who": actor(user).lower()})
        for start in range(0, len(rows), 500):
            await db.execute(text(imports._INSERT_ROWS_SQL), {
                "org": org, "id": run_id, "rows": json.dumps([
                    {"n": n, "c": r} for n, r in
                    enumerate(rows[start:start + 500], start + 1)])})
        return await _out(db, await _run(db, run_id))


@router.get("/bulk/{run_id}", response_model=BulkOut, dependencies=_ADMIN)
async def get_bulk(
    run_id: str, _user: UserContext = Depends(get_current_user),
) -> BulkOut:
    async with _tenant_session() as db:
        return await _out(db, await _run(db, run_id))


@router.delete("/bulk/{run_id}", status_code=204, dependencies=_ADMIN)
async def remove_bulk(
    run_id: str, _user: UserContext = Depends(get_current_user),
) -> Response:
    """Remove a draft. One that started stays, for its Undo."""
    async with _tenant_session() as db:
        if (await _run(db, run_id, lock=True)).state != "draft":
            raise imports._refuse(409, "started", "This bulk edit started already.")
        await db.execute(text(
            "DELETE FROM crm_import_runs WHERE organization_id = CAST(:org AS uuid) "
            "AND id = CAST(:id AS uuid)"), {"org": imports._org(), "id": run_id})
    return Response(status_code=204)


@router.post("/bulk/{run_id}/start", response_model=BulkOut, dependencies=_ADMIN)
async def start_bulk(run_id: str, user: UserContext = Depends(get_current_user)) -> BulkOut:
    """Start a draft, or go on with one that paused. The run then answers to the
    admin who started it, and each batch checks that right again (:func:`is_admin`)."""
    async with _tenant_session() as db:
        await _no_mirror(db)
        run = await _run(db, run_id, lock=True)
        args = {"org": imports._org(), "id": run_id, "who": actor(user).lower()}
        if run.state in ("draft", "running") and await held_back(db, run):
            raise imports._refuse(422, "owner", "The new owner is not a member of your "
                                                "company now. Pick another one.")
        if run.state == "draft":
            if not (from_jsonb(run.counts) or {}).get("change"):
                raise imports._refuse(409, "nothing", "No record would change.")
            await db.execute(text(_START_SQL), args)
        elif run.state == "running":
            await db.execute(text(_GO_ON_SQL), args)
        else:
            raise imports._refuse(409, "ended", "This bulk edit ended already.")
        out = await _out(db, await _run(db, run_id))
    imports._spawn(str(imports._org()), run_id)
    return out


@router.post("/bulk/{run_id}/stop", response_model=BulkOut, dependencies=_ADMIN)
async def stop_bulk(
    run_id: str, _user: UserContext = Depends(get_current_user),
) -> BulkOut:
    """End a running one. The records that it changed stay, and Undo is offered."""
    async with _tenant_session() as db:
        run = await _run(db, run_id, lock=True)
        if run.state != "running":
            raise imports._refuse(409, "ended", "This bulk edit does not run now.")
        await imports._finish(db, run)
        return await _out(db, await _run(db, run_id))


@router.post("/bulk/{run_id}/undo", response_model=BulkOut, dependencies=_ADMIN)
async def undo_bulk(run_id: str, user: UserContext = Depends(get_current_user)) -> BulkOut:
    """Put the old values back: the one Undo of its row of the Change history."""
    async with _tenant_session() as db:
        run = await _run(db, run_id)
    if not run.change_id:
        raise imports._refuse(409, "not_ended", "This bulk edit has nothing to undo yet.")
    await change_log.undo_change(str(run.change_id), user)
    async with _tenant_session() as db:
        return await _out(db, await _run(db, run_id))


__all__ = ["FIELDS", "MAX_RECORDS", "write_rows"]
