"""CRM · the tags of records (CRX-2, slice 6e).

Spec: ``project-docs/specs/crm_complete.md`` §12 6e.

    GET    /crm/tags?counts=                    the tags of the company
    POST   /crm/tags                            make a tag (each member)
    PATCH  /crm/tags/{tag_id}                   rename or colour one (a CRM admin)
    DELETE /crm/tags/{tag_id}                   delete one (a CRM admin)
    GET    /crm/tags/on/{entity}/{record_id}    the tags of one record
    POST   /crm/tags/on/{entity}/{record_id}    put a tag on it, by id or by name
    DELETE /crm/tags/on/{entity}/{record_id}/{tag_id}    take one off

**The gates.** The CRM router, then ``flags.require_crm_tags`` (404 off
``CRM_TAGS_ORGS``). A Mirror CRM reads tags, and each write is 409, because its
records come from Zoho. The org is the bound session, never a key of the request
(R5), and FORCE RLS holds both tables (migration 740).

**One filter.** :data:`KEY` is the key of the filter, in the place of a custom
field: ``custom.~tag.in=<id>,<id>``. :func:`list_filters` runs in
``core.extra_filters``, the ONE list builder. So the list, the board, the export,
the counts, the bulk edit and the chat's reads take the same records. No custom
field can have this key, because a key starts with a letter. Two tags match a
record with any of them. The id of a tag that went matches no record. A name
that no tag has is a 422 that says it, so the chat never counts all the records.

**A saved list** is a saved view with a tag filter. :func:`pin` turns a name into
an id when a view is saved, so a rename changes no saved view.

**One name.** The fold is ``import_plan.fold``: two names that differ by case or
spaces are one tag.

**Quiet.** A tag changes no column of a record, so no time of the record moves, no
automation runs, and nobody gets a message.

**A record that goes.** A link holds two ids and no name. A record that is deleted
shows in no list and in no count, and one that comes back with its id has its
tags again. ⚠️ A merge of two records calls :func:`move`. A delete that is final
calls :func:`forget`.

Fence: ``tests/unit/test_crm_tags_r8.py``.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from typing import Any, Literal

from acb_auth import UserContext, get_current_user, require_permission
from fastapi import Depends, HTTPException, Query, Request, Response
from gateway.routes.crm import change_log, flags
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.change_log import Change, Logged, log_change, quoted
from gateway.routes.crm.core import (
    ENTITIES,
    Entity,
    _tenant_session,
    actor,
    current_tenant,
    in_parts,
    load_row,
    refuse_in_mirror_mode,
    router,
)
from gateway.routes.crm.fields import FieldDef
from gateway.routes.crm.import_plan import fold
from gateway.routes.crm.own_modules import _clean, _plain, _read_body, _refused
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

#: The area of the Change history.
AREA = "tag"
#: The key of the filter, in the place of the key of a custom field.
KEY = "~tag"
NAME_MAX = 40
#: The most tags of one company, and of one record.
MAX_TAGS = 200
MAX_ON_RECORD = 20
#: The names of ``src/lib/statusAccent.ts``. A new tag takes the next one.
COLORS = ("blue", "green", "amber", "violet", "red", "gray")
Color = Literal["blue", "green", "amber", "violet", "red", "gray"]

_GUARDS = [Depends(flags.require_crm_tags)]
_ADMIN = [*_GUARDS, require_permission(ADMIN_PERMISSION)]
_MIRROR = "Your CRM shows a copy of Zoho. Change the tags of a record in Zoho."
_GONE = ("tag_gone", "This tag was deleted.")

_MINE = "organization_id = CAST(:org AS uuid)"
_LIST_SQL = f"SELECT id, name, color FROM crm_tags WHERE {_MINE} ORDER BY name_fold"
_ONE_SQL = f"SELECT id, name, name_fold, color FROM crm_tags WHERE {_MINE} AND id = CAST(:id AS uuid)"
_INSERT_SQL = (
    "INSERT INTO crm_tags (organization_id, name, name_fold, color, created_by) VALUES "
    "(CAST(:org AS uuid), :name, :fold, :color, :who) RETURNING id, name, name_fold, color"
)
#: The records that are there now, by tag.
_COUNT_SQL = (
    "SELECT r.tag_id, count(*) AS n FROM crm_record_tags r "
    "WHERE r.organization_id = CAST(:org AS uuid) AND ("
    + " OR ".join(f"(r.entity = '{e.slug}' AND EXISTS (SELECT 1 FROM {e.table} x "
                  "WHERE x.id = r.record_id))" for e in ENTITIES.values())
    + ") GROUP BY r.tag_id"
)
_ON_SQL = (
    "SELECT t.id, t.name, t.color FROM crm_record_tags r JOIN crm_tags t "
    "ON t.organization_id = r.organization_id AND t.id = r.tag_id "
    "WHERE r.organization_id = CAST(:org AS uuid) AND r.entity = :entity "
    "AND r.record_id = CAST(:record AS uuid) ORDER BY t.name_fold"
)
_LINK = f"{_MINE} AND entity = :entity"
_PUT_SQL = (
    "INSERT INTO crm_record_tags (organization_id, entity, tag_id, record_id) VALUES "
    "(CAST(:org AS uuid), :entity, CAST(:tag AS uuid), CAST(:record AS uuid)) "
    "ON CONFLICT DO NOTHING"
)


def _links_gone(where: str) -> str:
    """Delete links. Each delete takes its rows in the one order, so two deletes at
    once wait for each other and never block each other."""
    return (
        "WITH held AS MATERIALIZED (SELECT entity, tag_id, record_id FROM crm_record_tags "
        f"WHERE {where} ORDER BY entity, tag_id, record_id FOR UPDATE) "
        "DELETE FROM crm_record_tags t USING held h WHERE t.organization_id = "
        "CAST(:org AS uuid) AND t.entity = h.entity AND t.tag_id = h.tag_id "
        "AND t.record_id = h.record_id"
    )


_OFF_SQL = _links_gone(
    f"{_LINK} AND tag_id = CAST(:tag AS uuid) AND record_id = ANY(CAST(:ids AS uuid[]))")
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"


# ── The wire ────────────────────────────────────────────────────────────────


class TagOut(BaseModel):
    id: str
    name: str
    color: str
    #: The records with it, with ``?counts=true`` only.
    records: int | None = None


class TagsOut(BaseModel):
    tags: list[TagOut]
    #: True for a CRM admin, who may rename and delete a tag.
    can_edit: bool = False


class TagIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=200)


class TagPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    color: Color | None = None


class TagOn(BaseModel):
    """The body of ``POST /crm/tags/on/…``: a tag, or the name of one to make."""

    model_config = ConfigDict(extra="forbid")

    tag_id: uuid.UUID | None = None
    name: str | None = Field(default=None, max_length=200)


class RecordTags(BaseModel):
    tags: list[TagOut]


def _org() -> str | None:
    org = current_tenant()
    return str(org) if org else None


def _out(row: Any, records: int | None = None) -> TagOut:
    return TagOut(id=str(row.id), name=row.name, color=row.color, records=records)


# ── The store ───────────────────────────────────────────────────────────────


def _uuid(value: Any) -> str | None:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        return None


async def read_tags(db: Any) -> list[TagOut]:
    return [_out(r) for r in (await db.execute(text(_LIST_SQL), {"org": _org()})).fetchall()]


async def live(db: Any, tag_id: Any, *, hold: bool = False, lock: bool = False) -> Any | None:
    """The tag, or None. *hold* keeps it to the end of the transaction, so no
    delete lands between this read and a write that names it."""
    found = _uuid(tag_id) if tag_id else None
    if found is None:
        return None
    sql = _ONE_SQL + (" FOR UPDATE" if lock else " FOR KEY SHARE" if hold else "")
    return (await db.execute(text(sql), {"org": _org(), "id": found})).first()


def _checked_name(raw: str) -> str:
    name = _clean(raw)
    if not _plain(name, NAME_MAX) or "," in name:
        raise _refused(422, "tag_name", (
            f"A tag has 1 to {NAME_MAX} characters, with at least one letter or digit and "
            "no comma."), "name")
    return name


async def _make(db: Any, raw: str, who: str) -> Any:
    """The tag with this name: the one that is there, or a new one."""
    name = _checked_name(raw)
    await db.execute(text(_LOCK_SQL), {"key": f"crm_tags:{_org()}"})
    found = (await db.execute(
        text(f"SELECT id, name, color FROM crm_tags WHERE {_MINE} AND name_fold = :fold "
             "FOR KEY SHARE"), {"org": _org(), "fold": fold(name)})).first()
    if found is not None:
        return found
    count = (await db.execute(
        text(f"SELECT count(*) FROM crm_tags WHERE {_MINE}"), {"org": _org()})).scalar() or 0
    if count >= MAX_TAGS:
        raise _refused(409, "too_many_tags", (
            f"Your company has {MAX_TAGS} tags, which is the most. An admin can delete one."))
    return (await db.execute(text(_INSERT_SQL), {
        "org": _org(), "name": name, "fold": fold(name), "who": who,
        "color": COLORS[count % len(COLORS)]})).first()


async def has(db: Any, slug: str, record_id: str, tag_id: str) -> bool:
    return (await db.execute(text(
        f"SELECT 1 FROM crm_record_tags WHERE {_LINK} AND tag_id = CAST(:tag AS uuid) "
        "AND record_id = CAST(:record AS uuid)"),
        {"org": _org(), "entity": slug, "tag": tag_id, "record": record_id})).first() is not None


async def put(db: Any, slug: str, record_id: str, tag_id: str) -> str:
    """Put a tag on a record: ``put``, ``had`` or ``full``. The caller holds the row
    of the record, so two writers never pass the bound together."""
    args = {"org": _org(), "entity": slug, "tag": tag_id, "record": record_id}
    row = (await db.execute(text(
        "SELECT count(*) AS n, COALESCE(bool_or(tag_id = CAST(:tag AS uuid)), false) AS had "
        f"FROM crm_record_tags WHERE {_LINK} AND record_id = CAST(:record AS uuid)"),
        args)).first()
    if row.had:
        return "had"
    if row.n >= MAX_ON_RECORD:
        return "full"
    await db.execute(text(_PUT_SQL), args)
    return "put"


async def take_off(db: Any, slug: str, record_ids: Sequence[str], tag_id: str) -> int:
    """Take a tag off records. The count of the ones that had it."""
    return (await db.execute(text(_OFF_SQL), {
        "org": _org(), "entity": slug, "tag": tag_id, "ids": list(record_ids)})).rowcount


async def put_back(db: Any, slug: str, record_ids: Sequence[str], tag_id: str) -> tuple[int, int]:
    """Put a tag on records again, for an Undo: ``(put, not put)``. A record that is
    gone counts in neither. A tag that was deleted goes on none."""
    table, ids = ENTITIES[slug].table, list(record_ids)
    here = (await db.execute(text(
        f"SELECT id FROM {table} WHERE id = ANY(CAST(:ids AS uuid[])) ORDER BY id FOR UPDATE"),
        {"ids": ids})).fetchall()
    if await live(db, tag_id, hold=True) is None:
        return 0, len(here)
    done = (await db.execute(text(
        "INSERT INTO crm_record_tags (organization_id, entity, tag_id, record_id) "
        "SELECT CAST(:org AS uuid), :entity, CAST(:tag AS uuid), x.id "
        "FROM unnest(CAST(:ids AS uuid[])) AS x(id) WHERE (SELECT count(*) FROM crm_record_tags r "
        "WHERE r.organization_id = CAST(:org AS uuid) AND r.entity = :entity "
        f"AND r.record_id = x.id) < {MAX_ON_RECORD} ON CONFLICT DO NOTHING"),
        {"org": _org(), "entity": slug, "tag": tag_id, "ids": [str(r.id) for r in here]})).rowcount
    held = (await db.execute(text(
        f"SELECT count(*) FROM crm_record_tags WHERE {_LINK} AND tag_id = CAST(:tag AS uuid) "
        "AND record_id = ANY(CAST(:ids AS uuid[]))"),
        {"org": _org(), "entity": slug, "tag": tag_id, "ids": [str(r.id) for r in here]})).scalar()
    return done, len(here) - int(held or 0)


async def with_other_tag(db: Any, slug: str, record_ids: Sequence[str],
                         tag_id: str | None) -> set[str]:
    """The records that have a tag other than *tag_id*, so a person tagged them."""
    return {str(r.record_id) for r in (await db.execute(text(
        f"SELECT DISTINCT record_id FROM crm_record_tags WHERE {_LINK} "
        "AND record_id = ANY(CAST(:ids AS uuid[])) "
        "AND tag_id IS DISTINCT FROM CAST(:tag AS uuid)"),
        {"org": _org(), "entity": slug, "ids": list(record_ids), "tag": tag_id}))}


async def forget(
    db: Any, slug: str, record_ids: Iterable[str], *, org: str | None = None,
) -> None:
    """Remove the tags of records that go for good. A job names its *org*. It runs off
    the flag too, because a company can hold tags from a day when it was on."""
    await db.execute(text(
        _links_gone(f"{_LINK} AND record_id = ANY(CAST(:ids AS uuid[]))")),
        {"org": org or _org(), "entity": slug, "ids": [str(i) for i in record_ids]})


async def to_copy(db: Any, slug: str, from_id: str, to_id: str) -> int:
    """How many tags :func:`copy` would give, for the Compare of a merge."""
    return int((await db.execute(text(
        "SELECT LEAST(count(*), GREATEST(0, CAST(:most AS int) - (SELECT count(*) "
        f"FROM crm_record_tags WHERE {_LINK} AND record_id = CAST(:to AS uuid)))) "
        f"FROM crm_record_tags t WHERE {_LINK} AND record_id = CAST(:from AS uuid) "
        "AND NOT EXISTS (SELECT 1 FROM crm_record_tags x WHERE x.organization_id = "
        "t.organization_id AND x.entity = t.entity AND x.tag_id = t.tag_id "
        "AND x.record_id = CAST(:to AS uuid))"),
        {"org": _org(), "entity": slug, "from": str(from_id), "to": str(to_id),
         "most": MAX_ON_RECORD})).scalar() or 0)


async def copy(db: Any, slug: str, from_id: str, to_id: str) -> list[str]:
    """Give the tags of one record to another one too, for a merge (CRX 6b). It gives
    the ids of the tags that are new there. The caller holds both records. A record has
    no more than :data:`MAX_ON_RECORD`, so the oldest tags of *from_id* come first."""
    made = (await db.execute(text(
        # It holds each tag, so a tag that someone deletes now is no error.
        "WITH mine AS MATERIALIZED (SELECT id FROM crm_tags "
        "WHERE organization_id = CAST(:org AS uuid) AND id IN (SELECT tag_id "
        f"FROM crm_record_tags WHERE {_LINK} AND record_id = CAST(:from AS uuid)) "
        "ORDER BY id FOR KEY SHARE) "
        "INSERT INTO crm_record_tags (organization_id, entity, tag_id, record_id) "
        "SELECT organization_id, entity, tag_id, CAST(:to AS uuid) FROM (SELECT * "
        f"FROM crm_record_tags t WHERE {_LINK} AND record_id = CAST(:from AS uuid) "
        "AND tag_id IN (SELECT id FROM mine) AND NOT EXISTS (SELECT 1 FROM crm_record_tags x WHERE "
        "x.organization_id = t.organization_id AND x.entity = t.entity "
        "AND x.tag_id = t.tag_id AND x.record_id = CAST(:to AS uuid)) "
        "ORDER BY created_at NULLS LAST, tag_id LIMIT GREATEST(0, CAST(:most AS int) - "
        f"(SELECT count(*) FROM crm_record_tags WHERE {_LINK} "
        "AND record_id = CAST(:to AS uuid)))) t "
        "ON CONFLICT DO NOTHING RETURNING tag_id"),
        {"org": _org(), "entity": slug, "from": str(from_id), "to": str(to_id),
         "most": MAX_ON_RECORD})).fetchall()
    return [str(r.tag_id) for r in made]


# ── The filter ──────────────────────────────────────────────────────────────


async def _ids(db: Any, words: Iterable[str]) -> list[str]:
    """The id of each word. An id stays as it is, also of a tag that went. A name
    that no tag has is a 422."""
    out: list[str] = []
    names: dict[str, str] | None = None
    for word in words:
        found = _uuid(word)
        if found is None:
            if names is None:
                names = {fold(t.name): t.id for t in await read_tags(db)}
            found = names.get(fold(word))
        if found is None:
            raise _refused(422, "tag_unknown", f"Your CRM has no tag called {quoted(word)}.", KEY)
        out.append(found)
    return list(dict.fromkeys(out))


async def list_filters(
    db: Any, entity: Entity, custom: Iterable[tuple[str, str]],
) -> tuple[list[tuple[str, str]], list[str], dict[str, Any]]:
    """The pairs of *custom* that name no tag, and the tag filter as SQL and bound
    values. Off the flag, no pair is taken, so the list refuses it by name."""
    left: list[tuple[str, str]] = []
    words: list[str] = []
    asked = False
    for name, value in custom:
        if name not in (KEY, f"{KEY}.in") or not flags.tags_allowed(_org()):
            left.append((name, value))
            continue
        asked = True
        words.extend(in_parts(value) if name != KEY else [value])
    if not asked:
        return left, [], {}
    found = await _ids(db, [w for w in words if w.strip()])
    if not found:
        raise _refused(422, "tag_unknown", "Name a tag to filter by.", KEY)
    return left, [
        "id IN (SELECT tagged.record_id FROM crm_record_tags tagged "
        "WHERE tagged.organization_id = CAST(:tag_org AS uuid) AND tagged.entity = :tag_entity "
        "AND tagged.tag_id = ANY(CAST(:tag_ids AS uuid[])))",
    ], {"tag_org": _org(), "tag_entity": entity.slug, "tag_ids": found}


async def pin(db: Any, filters: dict[str, Any]) -> dict[str, Any]:
    """The filters of a view, with each tag by its id."""
    custom = filters.get("custom")
    if not isinstance(custom, dict) or not custom.get(KEY) or not flags.tags_allowed(_org()):
        return filters
    return {**filters, "custom": {**custom, KEY: await _ids(db, custom[KEY])}}


async def chat_field(db: Any, slug: str) -> FieldDef | None:
    """The tag filter as one field, for the field list of the chat. None when a Zoho
    module stands in for *slug*, because a read of the module refuses it."""
    from gateway.routes.crm.overlay import SLOT_OF, overlay_of

    if not flags.tags_allowed(_org()):
        return None
    names = [t.name for t in await read_tags(db)]
    if not names or await overlay_of(db, _org(), SLOT_OF.get(slug)) is not None:
        return None
    return FieldDef(key=KEY, label="Tag", type="multiselect", position=0, visible=True,
                    source="native", options=[{"value": n, "label": n} for n in names])


# ── The routes ──────────────────────────────────────────────────────────────


def _entity(slug: str) -> Entity:
    if slug not in ENTITIES:
        raise _refused(422, "entity", "Pick a lead, a deal, a person or a company.")
    return ENTITIES[slug]


def _gone() -> HTTPException:
    return _refused(404, *_GONE)


async def _writable(db: Any) -> None:
    await refuse_in_mirror_mode(db, "mirror_mode_tags", _MIRROR, lock=True)


@router.get("/tags", response_model=TagsOut, response_model_exclude_none=True, dependencies=_GUARDS)
async def list_tags(
    counts: bool = Query(False), user: UserContext = Depends(get_current_user),
) -> TagsOut:
    async with _tenant_session() as db:
        found = await read_tags(db)
        if counts:
            n = {str(r.tag_id): r.n for r in (
                await db.execute(text(_COUNT_SQL), {"org": _org()}))}
            found = [t.model_copy(update={"records": n.get(t.id, 0)}) for t in found]
    return TagsOut(tags=found, can_edit=bool(user.has_permission(ADMIN_PERMISSION)))


@router.post("/tags", status_code=201, response_model=TagOut, dependencies=_GUARDS)
async def make_tag(request: Request, user: UserContext = Depends(get_current_user)) -> TagOut:
    """Make a tag. A name that is there already gives that tag."""
    body = await _read_body(request, TagIn)
    async with _tenant_session() as db:
        await _writable(db)
        return _out(await _make(db, body.name, actor(user).lower()))


async def _patch(db: Any, user: Any, tag_id: str, body: TagPatch, *,
                 undoes: str | None = None) -> Any:
    old = await live(db, tag_id, lock=True)
    if old is None:
        raise _gone()
    name = old.name if body.name is None else _checked_name(body.name)
    color = body.color or old.color
    before, after = change_log.diff(
        {"name": old.name, "color": old.color}, {"name": name, "color": color})
    if not after:
        return old
    try:
        new = (await db.execute(text(
            "UPDATE crm_tags SET name = :name, name_fold = :fold, color = :color "
            f"WHERE {_MINE} AND id = CAST(:id AS uuid) RETURNING id, name, color"),
            {"org": _org(), "id": str(old.id), "name": name, "fold": fold(name),
             "color": color})).first()
    except IntegrityError:
        raise _refused(409, "tag_taken", f"You have a tag called {quoted(name)} already.",
                       "name") from None
    said = (f"Renamed the tag {quoted(old.name)} to {quoted(name)}" if "name" in after
            else f"Changed the colour of the tag {quoted(name)}")
    await log_change(db, user, Change(
        AREA, change_log.CHANGE, said, change_log.TEAM, str(old.id), before=before, after=after),
        undoes=undoes)
    return new


@router.patch("/tags/{tag_id}", response_model=TagOut, dependencies=_ADMIN)
async def change_tag(
    tag_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> TagOut:
    """Rename or colour a tag. Its id stays, so each saved view goes on."""
    body = await _read_body(request, TagPatch)
    async with _tenant_session() as db:
        await _writable(db)
        return _out(await _patch(db, user, tag_id, body))


@router.delete("/tags/{tag_id}", status_code=204, dependencies=_ADMIN)
async def delete_tag(tag_id: str, user: UserContext = Depends(get_current_user)) -> Response:
    """Delete a tag, and take it off each record. No record goes. It has no Undo,
    so the screen asks first, with the count of the records."""
    async with _tenant_session() as db:
        await _writable(db)
        old = await live(db, tag_id, lock=True)
        if old is None:
            raise _gone()
        n = {str(r.tag_id): r.n for r in (await db.execute(text(_COUNT_SQL), {"org": _org()}))}
        # The links first, in the order of each other delete. The foreign key has none.
        await db.execute(text(_links_gone(f"{_MINE} AND tag_id = CAST(:id AS uuid)")),
                         {"org": _org(), "id": str(old.id)})
        await db.execute(text(f"DELETE FROM crm_tags WHERE {_MINE} AND id = CAST(:id AS uuid)"),
                         {"org": _org(), "id": str(old.id)})
        await log_change(db, user, Change(
            AREA, change_log.DELETE, f"Deleted the tag {quoted(old.name)}", change_log.TEAM,
            str(old.id), before={"name": old.name, "color": old.color,
                                 "records": n.get(str(old.id), 0)}, reversible=False))
    return Response(status_code=204)


@change_log.undoes(AREA)
async def _undo_tag(db: Any, user: UserContext, logged: Logged) -> None:
    """Put the old name and colour back."""
    await _writable(db)
    tag = await live(db, logged.entity_id, lock=True)
    if tag is None or any(getattr(tag, k) != v for k, v in (logged.after or {}).items()):
        raise change_log.changed_since()
    await _patch(db, user, str(tag.id), TagPatch(**(logged.before or {})), undoes=logged.id)


async def _record(db: Any, entity: Entity, record_id: str, *, lock: bool = False) -> str:
    """The id of a record of this company, or 404."""
    found = _uuid(record_id)
    row = await load_row(db, entity.table, found, lock=lock) if found else None
    if row is None:
        raise _refused(404, "no_record", "This record is not in your CRM.")
    return str(found)


async def _on(db: Any, entity: Entity, record_id: str) -> RecordTags:
    rows = (await db.execute(text(_ON_SQL), {
        "org": _org(), "entity": entity.slug, "record": record_id})).fetchall()
    return RecordTags(tags=[_out(r) for r in rows])


@router.get("/tags/on/{entity}/{record_id}", response_model=RecordTags,
            response_model_exclude_none=True, dependencies=_GUARDS)
async def record_tags(entity: str, record_id: str,
                      user: UserContext = Depends(get_current_user)) -> RecordTags:
    target = _entity(entity)
    async with _tenant_session() as db:
        return await _on(db, target, await _record(db, target, record_id))


@router.post("/tags/on/{entity}/{record_id}", response_model=RecordTags,
             response_model_exclude_none=True, dependencies=_GUARDS)
async def put_tag(entity: str, record_id: str, request: Request,
                  user: UserContext = Depends(get_current_user)) -> RecordTags:
    """Put a tag on a record. With a name, the tag is made when no tag has it."""
    target = _entity(entity)
    body = await _read_body(request, TagOn)
    if (body.tag_id is None) == (body.name is None):
        raise _refused(422, "tag", "Name one tag.")
    async with _tenant_session() as db:
        await _writable(db)
        found = await _record(db, target, record_id, lock=True)
        tag = (await live(db, body.tag_id, hold=True) if body.name is None
               else await _make(db, body.name, actor(user).lower()))
        if tag is None:
            raise _gone()
        if await put(db, target.slug, found, str(tag.id)) == "full":
            raise _refused(409, "too_many_tags",
                           f"This record has {MAX_ON_RECORD} tags, which is the most.")
        return await _on(db, target, found)


@router.delete("/tags/on/{entity}/{record_id}/{tag_id}", response_model=RecordTags,
               response_model_exclude_none=True, dependencies=_GUARDS)
async def take_tag(entity: str, record_id: str, tag_id: str,
                   user: UserContext = Depends(get_current_user)) -> RecordTags:
    """Take a tag off a record. A record that has it not is no error."""
    target = _entity(entity)
    async with _tenant_session() as db:
        await _writable(db)
        found = await _record(db, target, record_id, lock=True)
        tag = _uuid(tag_id)
        if tag is not None:
            await take_off(db, target.slug, [found], tag)
        return await _on(db, target, found)


# ── The Undo of an import and of a bulk edit ────────────────────────────────


async def undo_marks(
    db: Any, writes: Sequence[Mapping[str, Any]], made: Mapping[tuple[str, str], str],
) -> tuple[int, int]:
    """Take back the ``tagged`` and ``untagged`` marks of a run: ``(back, kept)``. A
    record that the run made goes away whole, so it needs none."""
    groups: dict[tuple[str, str, str], set[str]] = {}
    for w in writes:
        if w["a"] in ("tagged", "untagged") and (w["e"], w["id"]) not in made:
            groups.setdefault((w["e"], w["a"], w["tag"]), set()).add(w["id"])
    back = kept = 0
    for (slug, act, tag), ids in groups.items():
        if act == "tagged":
            back += await take_off(db, slug, sorted(ids), tag)
        else:
            put_again, left = await put_back(db, slug, sorted(ids), tag)
            back, kept = back + put_again, kept + left
    return back, kept


__all__ = ["KEY", "MAX_ON_RECORD", "chat_field", "copy", "forget", "list_filters", "pin"]
