"""CRM · views — saved views of the CRM lists and boards (WS-53 CRM-Q8, CRM-S2).

Spec: ``project-docs/specs/crm_platform.md`` §5.3, §6 and §18.5.

    GET    /crm/views?entity=       the caller's own views and the shared ones
    POST   /crm/views               create a view (private, unless an admin shares it)
    PATCH  /crm/views/{id}          rename, change or share (the owner, or an admin)
    DELETE /crm/views/{id}          the owner, or an admin
    PUT    /crm/views/{id}/pin      a saved funnel on the caller's CRM Home
    DELETE /crm/views/{id}/pin      and off it

A saved funnel is a view of the entity ``funnel`` (CRX 5e). Its rules are in
``saved_funnels.py``, and an org outside ``CRM_SAVED_FUNNELS_ORGS`` has none.

A view is a saved list: the filters, the sort, the chosen custom columns, the
layout and the deal pipeline. It follows the shape of ``pm_views``.

**Who sees what.** A private view belongs to the member who made it. Row level
security binds the organization, and the SQL here binds the owner, so another
member never reads a private view and never learns that it exists (a PATCH or a
DELETE of it answers 404). A shared view shows to the whole organization. The
members that did not make it may read it and may not change it (403), unless
they are admins.

**Who may share.** Only a holder of ``admin:access:manage`` sets ``shared``.

**Mirror mode.** A view is not a CRM record. The routes write ``crm_views`` and
never a record table, so they work in Mirror mode as well. The write guard
(``assert_writable``) has no part in them, and ``test_crm_mirror_readonly.py``
names this file as exempt.

The owner and the organization come from the session (R5). A request body names
neither.

**Change history** (WS-CRM CRM-M1, ``crm_conversational.md`` §8). Each of the
three writes logs one row through ``change_log.log_change``, in its own
transaction, at the ``own`` level of the ladder. The row of a private view is
private to its owner (``private_to``), so the Change history never shows it to
another member, an admin too. The Undo goes through the helper of the route,
with its owner checks: a create goes, a change goes back, and a deleted view
comes back with its id and its owner. A write that the CRM assistant sent logs
``via`` ``chat`` (``change_log.via_of``, P-3f, task 3956), and each other one
logs ``ui``. An Undo logs ``ui``, as before.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Query, Request, Response
from gateway.routes.crm import change_log, places, saved_funnels, tags
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.change_log import Change, Logged, log_change, quoted
from gateway.routes.crm.core import (
    FIELD_ENTITY_BY_SLUG,
    _tenant_session,
    actor,
    checked_uuid,
    from_jsonb,
    require_deal_pipeline,
    require_lead_pipeline,
    router,
)
from gateway.routes.crm.field_sql import (
    CORE_WORDS,
    FieldScope,
    core_scope_of,
    core_word_clause,
    core_word_name,
)
from gateway.routes.crm.fields import custom_defs
from gateway.routes.crm.flags import (
    core_filter_words_allowed,
    require_saved_funnels,
    tags_allowed,
)
from gateway.routes.crm.saved_funnels import FUNNEL, FunnelProblem
from gateway.routes.crm.value_groups import pin_filters
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import text

#: The longest name a view may have.
MAX_NAME = 120
#: The largest JSON a view may hold in ``filters``, ``sort`` or ``columns``.
MAX_JSON_BYTES = 8000
#: The filter keys that a view may carry. They are the URL names of the list.
FILTER_KEYS = frozenset({
    "q", "status", "owner", "source", "converted",
    "created_from", "created_to", "updated_from", "updated_to",
    "close_from", "close_to", "custom", "custom_words",
})

_RANGE_KEYS = (
    "created_from", "created_to", "updated_from", "updated_to",
    "close_from", "close_to",
)
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
#: The most custom filters, and options for each, that a view holds.
MAX_CUSTOM_FILTERS = 20
MAX_CUSTOM_OPTIONS = 50
#: CRM-UI-1g: the most filter words, and the longest value of one, that a
#: view holds in ``filters.custom_words``.
MAX_CUSTOM_WORDS = 20
MAX_WORD_VALUE = 200

CORE_ENTITIES = ("leads", "deals", "contacts", "organizations")

#: The header of ``GET /crm/views`` that says whether the caller holds
#: ``admin:access:manage`` (``1`` or ``0``), so may share a view and change or
#: delete the view of another member (P-3f, task 3956).
ADMIN_HEADER = "X-CRM-Admin"
#: A generic Zoho module list is a view scope too: ``module:<api_name>``
#: (CRM-U8). The name rule is the one of the URL grammar (``MODULE_NAME``).
MODULE_ENTITY = re.compile(r"module:[A-Za-z][A-Za-z0-9_]{0,99}")


def check_entity(value: str) -> str:
    """*value* when it names a core entity, ``module:<api_name>`` or, for an org
    with saved funnels, ``funnel`` (CRX 5e). Else 422-able."""
    if value == FUNNEL and saved_funnels.allowed():
        return value
    if value in CORE_ENTITIES or MODULE_ENTITY.fullmatch(value or ""):
        return value
    raise ValueError(
        f"Unknown entity. One of {list(CORE_ENTITIES)} or module:<api_name>."
    )


def _entity_query(entity: str = Query(...)) -> str:
    try:
        return check_entity(entity)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

_COLUMNS = (
    "id, entity, name, owner_email, shared, layout, filters, sort, columns, "
    "pipeline_id, position, pinned_by, created_at, updated_at"
)


class ViewIn(BaseModel):
    entity: str
    name: str
    layout: Literal["list", "board"] = "list"
    filters: dict[str, Any] = {}
    sort: dict[str, Any] | None = None
    columns: list[str] | None = None
    pipeline_id: str | None = None
    shared: bool = False

    @field_validator("entity")
    @classmethod
    def _entity_known(cls, value: str) -> str:
        return check_entity(value)


class ViewPatch(BaseModel):
    name: str | None = None
    layout: Literal["list", "board"] | None = None
    filters: dict[str, Any] | None = None
    sort: dict[str, Any] | None = None
    columns: list[str] | None = None
    pipeline_id: str | None = None
    shared: bool | None = None
    position: int | None = None


class ViewOut(BaseModel):
    id: str
    entity: str
    name: str
    owner_email: str
    shared: bool
    layout: str
    filters: dict[str, Any]
    sort: dict[str, Any] | None = None
    columns: list[str] | None = None
    pipeline_id: str | None = None
    position: int = 0
    #: True when the caller made the view. The UI shows edit controls on it.
    mine: bool = False
    #: WS-53 CRM-C4a: the custom filter keys that this read left out, because
    #: their field is retired. The stored view keeps them, and they apply
    #: again after a restore. Without this, each load of the view gives 422.
    #: CRM-UI-1g: each word of ``custom_words`` that the list cannot apply
    #: now goes here too (:func:`_without_retired`).
    skipped_filters: list[str] = []
    #: CRX 5e, a saved funnel only: the caller pinned it to the CRM Home.
    pinned: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    #: CRX 5e, the list of saved funnels only: each part that is gone, in words.
    problems: list[FunnelProblem] | None = Field(
        default=None, exclude_if=lambda value: value is None)
    created_at: str | None = None
    updated_at: str | None = None


def _wire(row: Any, me: str) -> ViewOut:
    def iso(value: Any) -> str | None:
        return value.isoformat() if value is not None else None

    return ViewOut(
        id=str(row.id), entity=row.entity, name=row.name,
        owner_email=row.owner_email, shared=bool(row.shared), layout=row.layout,
        filters=row.filters or {}, sort=row.sort, columns=row.columns,
        pipeline_id=str(row.pipeline_id) if row.pipeline_id else None,
        position=int(row.position or 0),
        mine=(row.owner_email or "").lower() == me,
        pinned=saved_funnels.pinned_for(row, me),
        created_at=iso(row.created_at), updated_at=iso(row.updated_at),
    )


def _clean_name(name: str) -> str:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise HTTPException(status_code=422, detail="A view needs a name.")
    if len(cleaned) > MAX_NAME:
        raise HTTPException(
            status_code=422, detail=f"A view name has at most {MAX_NAME} characters.",
        )
    return cleaned


def _check_json(label: str, value: Any) -> None:
    if len(json.dumps(value)) > MAX_JSON_BYTES:
        raise HTTPException(status_code=422, detail=f"The view {label} is too large.")


def _check_view_filters(entity: str, filters: dict[str, Any]) -> None:
    """The filters of a list, or the choices of a saved funnel (CRX 5e)."""
    if entity == FUNNEL:
        saved_funnels.check_choices(filters)
    else:
        _check_filters(filters)


def _check_filters(filters: dict[str, Any]) -> None:
    # CRX 11a: a view keeps the place filter for an org on CRM_PLACES_ORGS only.
    # Off the flag the name is unknown, as before the slice.
    keys = FILTER_KEYS | ({places.VIEW_KEY} if places.on_for_view() else frozenset())
    unknown = sorted(set(filters) - keys)
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown filter {unknown}. One of: {sorted(keys)}.",
        )
    if places.VIEW_KEY in filters:
        places.check_view_place(filters[places.VIEW_KEY])
    for key in _RANGE_KEYS:
        value = filters.get(key)
        if value is not None and not (
            isinstance(value, str) and _ISO_DATE.fullmatch(value)
        ):
            raise HTTPException(
                status_code=422, detail=f"'{key}' must be an ISO date (YYYY-MM-DD).",
            )
    for key in ("q", "status", "owner", "source"):
        if filters.get(key) is not None and not isinstance(filters[key], str):
            raise HTTPException(status_code=422, detail=f"'{key}' must be text.")
    if filters.get("converted") is not None and not isinstance(
        filters["converted"], bool,
    ):
        raise HTTPException(status_code=422, detail="'converted' must be true or false.")
    custom = filters.get("custom")
    if custom is not None:
        # The UI reads each value with `.join`, so the shape is a list of text.
        if not isinstance(custom, dict) or len(custom) > MAX_CUSTOM_FILTERS:
            raise HTTPException(
                status_code=422, detail="'custom' must map a field key to a list of options.",
            )
        for key, items in custom.items():
            if not (
                isinstance(items, list)
                and len(items) <= MAX_CUSTOM_OPTIONS
                and all(isinstance(i, str) and 0 < len(i) <= 200 for i in items)
            ):
                raise HTTPException(
                    status_code=422,
                    detail=f"'custom.{key}' must be a list of up to "
                           f"{MAX_CUSTOM_OPTIONS} options, each text.",
                )
    _check_custom_words(filters.get("custom_words"))
    _check_json("filters", filters)


def _check_custom_words(words: Any) -> None:
    """The shape of ``filters.custom_words``: it maps ``<key><word>`` to one
    text value (CRM-UI-1g). At most :data:`MAX_CUSTOM_WORDS` entries, each
    name a word of ``field_sql.CORE_WORDS`` after a key
    (``field_sql.core_word_name``), and each value 1 to
    :data:`MAX_WORD_VALUE` characters. A save checks each word against the
    fields of today too (:func:`_check_words_now`), and a read leaves out
    each word that the list cannot apply (:func:`_without_retired`)."""
    if words is None:
        return
    if not isinstance(words, dict) or len(words) > MAX_CUSTOM_WORDS:
        raise HTTPException(
            status_code=422,
            detail=f"'custom_words' must map up to {MAX_CUSTOM_WORDS} filter "
                   "names to a text value.",
        )
    for name, value in words.items():
        if core_word_name(name, ()) is None:
            raise HTTPException(
                status_code=422,
                detail=f"'custom_words.{name}' must end in one of "
                       f"{', '.join(CORE_WORDS)}, after a field key.",
            )
        if not (isinstance(value, str) and 0 < len(value) <= MAX_WORD_VALUE):
            raise HTTPException(
                status_code=422,
                detail=f"'custom_words.{name}' must be text of 1 to "
                       f"{MAX_WORD_VALUE} characters.",
            )


@dataclass(frozen=True)
class WordCheck:
    """The fields that the words of one core list read now (CRM-UI-1g).

    *scope* holds each live custom field, and *known* each custom key, a
    retired one too, so a known key wins as on the list. :meth:`problem`
    runs the parse and the check of the list itself
    (``field_sql.core_word_name`` and ``field_sql.core_word_clause``). So a
    word that a view serves is a word that the list applies.
    """

    scope: FieldScope
    known: frozenset[str]

    def problem(self, name: str, value: Any) -> str | None:
        """Why the list cannot apply ``custom.<name>=<value>`` now, or None."""
        found = core_word_name(name, self.known)
        if found is None:
            return f"'{name}' is no filter word of a custom field."
        key, end = found
        if key in self.known and key not in self.scope.fields:
            return f"'{key}' is a retired field. Restore it to filter by it."
        if not isinstance(value, str):
            return f"'{name}' needs a text value."
        try:
            core_word_clause(self.scope, key, end, value, 0)
        except HTTPException as exc:
            detail = exc.detail
            return str(detail.get("message") if isinstance(detail, dict) else detail)
        return None


async def word_check(db: Any, entity: str) -> WordCheck:
    """The :class:`WordCheck` of a core *entity*, from one read of its defs."""
    defs = await custom_defs(db, entity)
    return WordCheck(scope=core_scope_of(entity, defs),
                     known=frozenset(d.key for d in defs))


def words_on(entity: str, user: Any) -> bool:
    """True when the list of *entity* takes the filter words for the org of
    *user*: a core entity, and an org on ``CRM_CORE_FILTER_WORDS_ORGS``.
    The org comes from the session (R5)."""
    return entity in CORE_ENTITIES and core_filter_words_allowed(user.organization_id)


async def _check_words_now(db: Any, user: Any, entity: str,
                           filters: dict[str, Any]) -> None:
    """A save of ``filters.custom_words`` that the list cannot apply is a 422
    (CRM-UI-1g). With the flag off, or on a module view, every word is.
    Else each word must pass :meth:`WordCheck.problem`: the parse and the
    check of the list, on the fields of today."""
    words = filters.get("custom_words")
    if not words:
        return
    if not words_on(entity, user):
        raise HTTPException(
            status_code=422,
            detail=f"A view of {entity} holds no 'custom_words' for this organization.",
        )
    check = await word_check(db, entity)
    for name, value in words.items():
        problem = check.problem(name, value)
        if problem is not None:
            raise HTTPException(
                status_code=422, detail=f"'custom_words.{name}': {problem}",
            )


def _check_shape(
    entity: str, layout: str | None, sort: dict[str, Any] | None,
    columns: list[str] | None, pipeline_id: str | None,
) -> str | None:
    """Check the parts of a view that the entity limits. Returns the pipeline id."""
    if entity == FUNNEL:
        saved_funnels.check_shape(layout, sort, columns, pipeline_id)
        return None
    if layout == "board" and entity not in ("deals", "leads"):  # a module has none
        raise HTTPException(
            status_code=422, detail=f"{entity} have no board. Use the list layout.",
        )
    if sort is not None:
        _check_json("sort", sort)
    if columns is not None:
        if len(columns) > 50:
            raise HTTPException(status_code=422, detail="A view has at most 50 columns.")
        _check_json("columns", columns)
    if pipeline_id:
        if entity not in ("deals", "leads"):
            raise HTTPException(
                status_code=422, detail="Only a deals view or a leads view names a pipeline.",
            )
        return checked_uuid(pipeline_id, "pipeline_id")
    return None


async def _check_pipeline(db: Any, entity: str, pipeline_id: str) -> None:
    """A deals view names a deal pipeline, and a leads view names a lead
    pipeline (CRM-M4b). The other kind is a 404, as on the list itself."""
    if entity == "leads":
        await require_lead_pipeline(db, pipeline_id)
    else:
        await require_deal_pipeline(db, pipeline_id)


def _is_admin(user: UserContext) -> bool:
    return bool(user.has_permission(ADMIN_PERMISSION))


async def _load(db: Any, view_id: str, me: str) -> Any:
    """The view, or a 404. Another member's private view is a 404 as well, so
    its id does not leak. So is a saved funnel of an org with none (CRX 5e),
    and in Mirror mode it is a 409."""
    row = (await db.execute(
        text(f"SELECT {_COLUMNS} FROM crm_views WHERE id = CAST(:id AS uuid)"),
        {"id": checked_uuid(view_id, "id")},
    )).first()
    if row is None or not (row.shared or (row.owner_email or "").lower() == me):
        raise HTTPException(status_code=404, detail="View not found.")
    if row.entity == FUNNEL:
        if not saved_funnels.allowed():
            raise HTTPException(status_code=404, detail="View not found.")
        await saved_funnels.refuse_in_mirror(db)
    return row


@router.get("/views", response_model=list[ViewOut])
async def list_views(
    response: Response,
    entity: str = Depends(_entity_query),
    pinned: bool = Query(False),
    user: UserContext = Depends(get_current_user),
) -> list[ViewOut]:
    """The caller's own views and the shared ones for one entity. With *pinned*,
    only the saved funnels on the caller's CRM Home (CRX 5e). A list has no pin."""
    me = actor(user).lower()
    on_home = "AND CAST(:me AS text) = ANY(pinned_by) " if pinned and entity == FUNNEL else ""
    async with _tenant_session() as db:
        rows = (await db.execute(
            text(
                f"SELECT {_COLUMNS} FROM crm_views WHERE entity = :entity "
                f"AND (shared OR lower(owner_email) = :me) {on_home}"
                "ORDER BY position, created_at, id"
            ),
            {"entity": entity, "me": me},
        )).fetchall()
        if entity == FUNNEL:
            await saved_funnels.refuse_in_mirror(db)
            gone = await saved_funnels.problems(db, rows)
            response.headers[ADMIN_HEADER] = "1" if _is_admin(user) else "0"
            return [_wire(r, me).model_copy(update={"problems": gone[str(r.id)]})
                    for r in rows]
        retired = await _retired_keys(db, entity)
        if not tags_allowed(user.organization_id):
            # CRX 6e: the list refuses a tag filter, so the view opens without it.
            retired |= {tags.KEY}
        # CRM-UI-1g: the words of a core list, for an org on the flag only.
        # One read of the defs checks each word of each view.
        words = await word_check(db, entity) if words_on(entity, user) else None
        # CRX 11a: off the flag, or in Mirror mode, the list takes no place, so
        # the view opens without it and says so.
        place_off = not await places.view_place_on(db)
    # P-3f (task 3956): the admin fact, once for the whole answer. The body
    # is a JSON array that the client and the sandbox door read, so the fact
    # goes in a header, and the body keeps its shape. It is a fact for the
    # chat card. The 403 of each write stays the guard.
    response.headers[ADMIN_HEADER] = "1" if _is_admin(user) else "0"
    return [_without_retired(_wire(r, me), retired, words=words, place_off=place_off)
            for r in rows]


async def _retired_keys(db: Any, entity: str) -> frozenset[str]:
    """The custom keys of *entity* whose field is retired (CRM-C4a)."""
    rows = (await db.execute(
        # MIR-12a: a view of ``module:<name>`` reads no field of the
        # Salesforce mirror (crm_connectors.md §4.7).
        text("SELECT key, retired_at FROM crm_field_defs WHERE entity = :entity "
             "AND source IS DISTINCT FROM 'salesforce'"),
        {"entity": FIELD_ENTITY_BY_SLUG.get(entity, entity)},
    )).fetchall()
    return frozenset(r.key for r in rows if getattr(r, "retired_at", None) is not None)


def _without_retired(view: ViewOut, retired: frozenset[str], *,
                     words: WordCheck | None = None, place_off: bool = False) -> ViewOut:
    """*view* with each custom filter on a retired key left out, and named.

    The custom filter of the list refuses a retired key with 422 (§20.7 item
    11). The client sends a view's filters as they are, so the view read
    drops the key first. A list request that names a retired key is still 422.

    CRM-UI-1g: each entry of ``custom_words`` that the list cannot apply now
    is left out and named too. :meth:`WordCheck.problem` decides, with the
    parse and the check of the list: a retired or gone field, a word that
    the type does not take (after a Mirror sync changed the type), and a
    value that does not fit. With *words* None (the org is off
    ``CRM_CORE_FILTER_WORDS_ORGS``, or the view is of a module), every entry
    is left out and named, because the list refuses a word. So a view
    always opens (A7). The stored view keeps each word.
    """
    update: dict[str, Any] = {}
    skipped: list[str] = []
    custom = view.filters.get("custom")
    if retired and isinstance(custom, dict):
        gone = sorted(k for k in custom if k in retired)
        if gone:
            update["custom"] = {k: v for k, v in custom.items() if k not in retired}
            skipped.extend(gone)
    worded = view.filters.get("custom_words")
    if isinstance(worded, dict) and worded:
        def _served(name: str) -> bool:
            return words is not None and words.problem(name, worded[name]) is None

        gone = sorted(k for k in worded if not _served(k))
        if gone:
            update["custom_words"] = {k: v for k, v in worded.items() if _served(k)}
            skipped.extend(gone)
    if place_off and places.VIEW_KEY in view.filters:
        # CRX 11a: the list takes no place now, so the view opens wider and says so.
        skipped.append(places.VIEW_KEY)
    if not skipped:
        return view
    filters = {**view.filters, **update}
    if place_off:
        filters.pop(places.VIEW_KEY, None)
    return view.model_copy(update={
        "filters": filters,
        "skipped_filters": skipped,
    })


async def _pinned(db: Any, entity: str, filters: dict[str, Any]) -> dict[str, Any]:
    """CRX 2b: the filters with each value group by its id, so a rename changes
    no saved view. CRX 6e: each tag by its id too. An id is longer than a word, so
    the size is checked again."""
    if entity == FUNNEL:
        return await saved_funnels.check_save(db, saved_funnels.check_choices(filters))
    out = await tags.pin(db, await pin_filters(db, entity, filters))
    _check_json("filters", out)
    return out


async def _via(request: Request | None) -> str:
    """``chat`` when the CRM assistant sent this write, else ``ui``
    (``change_log.via_of``, P-3f, task 3956). FastAPI always passes the
    request. A direct call of the route function has none and logs ``ui``."""
    return await change_log.via_of(request) if request is not None else change_log.VIA_UI


@router.post("/views", response_model=ViewOut, status_code=201)
async def create_view(
    payload: ViewIn, user: UserContext = Depends(get_current_user),
    request: Request = None,  # type: ignore[assignment]  # FastAPI injects it
) -> ViewOut:
    """Create a view. It is private unless an admin asks for ``shared``."""
    me = actor(user).lower()
    if payload.shared and not _is_admin(user):
        raise HTTPException(status_code=403, detail="Only an admin shares a view.")
    name = _clean_name(payload.name)
    _check_view_filters(payload.entity, payload.filters)
    pipeline = _check_shape(
        payload.entity, payload.layout, payload.sort, payload.columns,
        payload.pipeline_id,
    )
    via = await _via(request)
    async with _tenant_session() as db:
        if payload.entity == FUNNEL:
            await saved_funnels.refuse_in_mirror(db)
        await _check_words_now(db, user, payload.entity, payload.filters)
        await places.refuse_view_place(db, payload.filters)  # CRX 11a: not in Mirror mode
        filters = await _pinned(db, payload.entity, payload.filters)
        if pipeline:
            # CRM-M4a repair 1: the board of a wrong kind answers 404, so the
            # save refuses it.
            await _check_pipeline(db, payload.entity, pipeline)
        nxt = (await db.execute(
            text("SELECT coalesce(max(position), -1) + 1 FROM crm_views "
                 "WHERE entity = :entity"),
            {"entity": payload.entity},
        )).scalar()
        row = (await db.execute(
            text(
                "INSERT INTO crm_views (entity, name, owner_email, shared, layout, "
                "filters, sort, columns, pipeline_id, position) VALUES "
                "(:entity, :name, :me, :shared, :layout, "
                "CAST(:filters AS jsonb), CAST(:sort AS jsonb), "
                "CAST(:columns AS jsonb), CAST(:pipeline AS uuid), :position) "
                f"RETURNING {_COLUMNS}"
            ),
            {
                "entity": payload.entity, "name": name, "me": me,
                "shared": payload.shared, "layout": payload.layout,
                "filters": json.dumps(filters),
                "sort": json.dumps(payload.sort) if payload.sort is not None else None,
                "columns": (
                    json.dumps(payload.columns) if payload.columns is not None else None
                ),
                "pipeline": pipeline, "position": int(nxt or 0),
            },
        )).first()
        await log_change(db, user, Change(
            area="view", action=change_log.CREATE,
            summary=f"Saved the {_noun(row)} {quoted(row.name)}",
            ladder=change_log.OWN, entity_id=str(row.id),
            after=_snapshot(row), private_to=_private_to(row),
        ), via=via)
    return _wire(row, me)


# ── Change history (CRM-M1) ─────────────────────────────────────────────────

#: The columns of a view that a Change history row keeps.
VIEW_LOG_KEYS: tuple[str, ...] = (
    "entity", "name", "layout", "filters", "sort", "columns", "pipeline_id",
    "shared", "position",
)
_JSON_KEYS = frozenset({"filters", "sort", "columns"})

#: Each field of a view, in the words of a summary.
_VIEW_WORDS: dict[str, str] = {
    "name": "name", "layout": "layout", "filters": "filters", "sort": "sort",
    "columns": "columns", "pipeline_id": "pipeline", "shared": "sharing",
    "position": "place",
}


def _snapshot(row: Any, *, owner: bool = False) -> dict[str, Any]:
    """The logged values of a view. A deleted view keeps its owner too, so
    its Undo can bring it back to that owner."""
    out = {
        k: from_jsonb(getattr(row, k, None)) if k in _JSON_KEYS else getattr(row, k, None)
        for k in VIEW_LOG_KEYS
    }
    if owner:
        out["owner_email"] = (row.owner_email or "").lower()
    return out


def _private_to(*rows: Any) -> str | None:
    """The owner, when a state of the view is private. Else None."""
    if all(bool(getattr(r, "shared", False)) for r in rows):
        return None
    return (rows[0].owner_email or "").lower() or None


def _noun(row: Any) -> str:
    """The word of a view in a summary."""
    return "funnel" if row.entity == FUNNEL else "view"


def _view_summary(row: Any, before: dict[str, Any], after: dict[str, Any]) -> str:
    if set(after) == {"name"}:
        return f"Renamed the {_noun(row)} {quoted(before['name'])} to {quoted(after['name'])}"
    words = sorted({_VIEW_WORDS.get(k, k) for k in after})
    return f"Changed the {_noun(row)} {quoted(row.name)}: {', '.join(words)}"


@router.patch("/views/{view_id}", response_model=ViewOut)
async def patch_view(
    view_id: str, payload: ViewPatch, user: UserContext = Depends(get_current_user),
    request: Request = None,  # type: ignore[assignment]  # FastAPI injects it
) -> ViewOut:
    """Change a view. The owner may, and so may an admin (on a view they can see)."""
    me = actor(user).lower()
    via = await _via(request)
    async with _tenant_session() as db:
        row = await patch_view_in(db, user, view_id, payload, via=via)
    return _wire(row, me)


async def patch_view_in(
    db: Any, user: Any, view_id: str, payload: ViewPatch,
    *, undoes: str | None = None, via: str = change_log.VIA_UI,
) -> Any:
    """The body of ``PATCH /crm/views/{id}``, in the caller's transaction.
    Returns the row. The route and the Undo of a change both call it, with
    the same owner checks. It logs one row when a value changes (CRM-M1)."""
    me = actor(user).lower()
    admin = _is_admin(user)
    given = payload.model_fields_set
    if payload.shared and not admin:
        raise HTTPException(status_code=403, detail="Only an admin shares a view.")
    row = await _load(db, view_id, me)
    if not admin and (row.owner_email or "").lower() != me:
        raise HTTPException(
            status_code=403, detail="Only the owner or an admin changes a view.",
        )
    sets: list[str] = []
    bound: dict[str, Any] = {"id": str(row.id)}
    layout = payload.layout if payload.layout is not None else row.layout
    if "name" in given:
        sets.append("name = :name")
        bound["name"] = _clean_name(payload.name or "")
    if "filters" in given and payload.filters is not None:
        _check_view_filters(row.entity, payload.filters)
        await places.refuse_view_place(db, payload.filters)  # CRX 11a: not in Mirror mode
        if undoes is None:
            # CRM-UI-1g: a PATCH checks its words on the fields of today. An
            # Undo puts back a stored state, and the read leaves out each
            # word that the list cannot apply now.
            await _check_words_now(db, user, row.entity, payload.filters)
        sets.append("filters = CAST(:filters AS jsonb)")
        bound["filters"] = json.dumps(
            await _pinned(db, row.entity, payload.filters)
            if undoes is None else payload.filters)
    pipeline = _check_shape(
        row.entity, layout,
        payload.sort if "sort" in given else None,
        payload.columns if "columns" in given else None,
        payload.pipeline_id if "pipeline_id" in given else None,
    )
    if pipeline:
        await _check_pipeline(db, row.entity, pipeline)  # as the create
    if "layout" in given and payload.layout is not None:
        sets.append("layout = :layout")
        bound["layout"] = payload.layout
    if "sort" in given:
        sets.append("sort = CAST(:sort AS jsonb)")
        bound["sort"] = (
            json.dumps(payload.sort) if payload.sort is not None else None
        )
    if "columns" in given:
        sets.append("columns = CAST(:columns AS jsonb)")
        bound["columns"] = (
            json.dumps(payload.columns) if payload.columns is not None else None
        )
    if "pipeline_id" in given:
        sets.append("pipeline_id = CAST(:pipeline AS uuid)")
        bound["pipeline"] = pipeline
    if "shared" in given and payload.shared is not None:
        sets.append("shared = :shared")
        bound["shared"] = payload.shared
    if "position" in given and payload.position is not None:
        sets.append("position = :position")
        bound["position"] = payload.position
    if not sets:
        return row
    updated = (await db.execute(
        text(
            f"UPDATE crm_views SET {', '.join(sets)}, updated_at = now() "
            f"WHERE id = CAST(:id AS uuid) RETURNING {_COLUMNS}"
        ),
        bound,
    )).first()
    keys = [k for k in VIEW_LOG_KEYS if k in given]
    old, new = _snapshot(row), _snapshot(updated)
    before, after = change_log.diff(
        {k: old[k] for k in keys}, {k: new[k] for k in keys},
    )
    if after:
        await log_change(db, user, Change(
            area="view", action=change_log.CHANGE,
            summary=_view_summary(row, before, after),
            ladder=change_log.OWN, entity_id=str(row.id),
            before=before, after=after, private_to=_private_to(row, updated),
        ), via=via, undoes=undoes)
    return updated


@router.delete("/views/{view_id}")
async def delete_view(
    view_id: str, user: UserContext = Depends(get_current_user),
    request: Request = None,  # type: ignore[assignment]  # FastAPI injects it
) -> dict[str, str]:
    """Delete a view. The owner may, and so may an admin."""
    via = await _via(request)
    async with _tenant_session() as db:
        row = await delete_view_in(db, user, view_id, via=via)
    return {"deleted": str(row.id)}


async def _set_pin(view_id: str, user: UserContext, *, pinned: bool) -> ViewOut:
    """Pin a saved funnel for the caller, or take the pin off (CRX 5e). Each
    member who sees the funnel may. It changes no view, so it logs no row."""
    me = actor(user).lower()
    async with _tenant_session() as db:
        row = await _load(db, view_id, me)
        await saved_funnels.set_pin(db, row, me, pinned=pinned)
        row = await _load(db, view_id, me)
    return _wire(row, me)


@router.put("/views/{view_id}/pin", response_model=ViewOut,
            dependencies=[Depends(require_saved_funnels)])
async def pin_view(
    view_id: str, user: UserContext = Depends(get_current_user),
) -> ViewOut:
    """Put a saved funnel on the caller's CRM Home."""
    return await _set_pin(view_id, user, pinned=True)


@router.delete("/views/{view_id}/pin", response_model=ViewOut,
               dependencies=[Depends(require_saved_funnels)])
async def unpin_view(
    view_id: str, user: UserContext = Depends(get_current_user),
) -> ViewOut:
    """Take a saved funnel off the caller's CRM Home."""
    return await _set_pin(view_id, user, pinned=False)


async def delete_view_in(
    db: Any, user: Any, view_id: str, *, undoes: str | None = None,
    via: str = change_log.VIA_UI,
) -> Any:
    """The body of ``DELETE /crm/views/{id}``, in the caller's transaction.
    Returns the row that went. The route and the Undo of a create both call
    it, with the same owner check. It logs one row (CRM-M1)."""
    me = actor(user).lower()
    row = await _load(db, view_id, me)
    if not _is_admin(user) and (row.owner_email or "").lower() != me:
        raise HTTPException(
            status_code=403, detail="Only the owner or an admin deletes a view.",
        )
    await db.execute(
        text("DELETE FROM crm_views WHERE id = CAST(:id AS uuid)"),
        {"id": str(row.id)},
    )
    await log_change(db, user, Change(
        area="view", action=change_log.DELETE,
        summary=f"Deleted the {_noun(row)} {quoted(row.name)}",
        ladder=change_log.OWN, entity_id=str(row.id),
        before=_snapshot(row, owner=True), private_to=_private_to(row),
    ), via=via, undoes=undoes)
    return row


#: A deleted view comes back with its own id and its own owner.
_RESTORE_SQL = (
    "INSERT INTO crm_views (id, entity, name, owner_email, shared, layout, "
    "filters, sort, columns, pipeline_id, position) VALUES "
    "(CAST(:id AS uuid), :entity, :name, :owner, :shared, :layout, "
    "CAST(:filters AS jsonb), CAST(:sort AS jsonb), "
    "CAST(:columns AS jsonb), CAST(:pipeline AS uuid), :position) "
    f"RETURNING {_COLUMNS}"
)


@change_log.undoes("view")
async def _undo_view(db: Any, user: Any, logged: Logged) -> None:
    """A create goes, a change goes back, and a deleted view comes back.

    Each path keeps the owner rule of the route. A deleted view comes back
    only for its owner, or for an admin when the view was shared. A view
    that is gone is a 409 ``gone``, and a view that changed again since the
    create or the change is a 409 ``changed_since``.
    """
    view_id = str(logged.entity_id or "")
    if logged.action in (change_log.CREATE, change_log.CHANGE):
        # A create and a change alike: the view must still be there, with
        # the values that this change left. Else 409, and nothing moves.
        # FOR UPDATE: the check holds until the write.
        current = (await db.execute(
            text(f"SELECT {_COLUMNS} FROM crm_views WHERE id = CAST(:id AS uuid) FOR UPDATE"),
            {"id": checked_uuid(view_id, "id")},
        )).first()
        if current is None:
            raise change_log.gone(logged.area)
        if not change_log.same_values(_snapshot(current), logged.after):
            raise change_log.changed_since()
        if logged.action == change_log.CREATE:
            await delete_view_in(db, user, view_id, undoes=logged.id)
            return
        await patch_view_in(
            db, user, view_id, ViewPatch(**(logged.before or {})), undoes=logged.id,
        )
        return
    before = dict(logged.before or {})
    owner = str(before.get("owner_email") or "").lower()
    me = actor(user).lower()
    if owner != me and not (bool(before.get("shared")) and _is_admin(user)):
        raise HTTPException(
            status_code=403, detail="Only the owner or an admin brings a view back.",
        )
    if (await db.execute(
        text("SELECT id FROM crm_views WHERE id = CAST(:id AS uuid)"), {"id": view_id},
    )).first() is not None:
        raise change_log.changed_since()
    try:
        entity = check_entity(str(before.get("entity") or ""))
    except ValueError as exc:  # a saved funnel of an org with none (CRX 5e)
        raise HTTPException(status_code=404, detail="View not found.") from exc
    if entity == FUNNEL:
        await saved_funnels.refuse_in_mirror(db)
    name = _clean_name(str(before.get("name") or ""))
    filters = before.get("filters") or {}
    _check_view_filters(entity, filters)
    await places.refuse_view_place(db, filters)  # CRX 11a: not in Mirror mode
    pipeline = _check_shape(
        entity, before.get("layout"), before.get("sort"), before.get("columns"),
        before.get("pipeline_id"),
    )
    row = (await db.execute(text(_RESTORE_SQL), {
        "id": view_id, "entity": entity, "name": name, "owner": owner,
        "shared": bool(before.get("shared")), "layout": before.get("layout") or "list",
        "filters": json.dumps(filters),
        "sort": json.dumps(before["sort"]) if before.get("sort") is not None else None,
        "columns": (
            json.dumps(before["columns"]) if before.get("columns") is not None else None
        ),
        "pipeline": pipeline, "position": int(before.get("position") or 0),
    })).first()
    await log_change(db, user, Change(
        area="view", action=change_log.CREATE,
        summary=f"Brought back the {_noun(row)} {quoted(row.name)}",
        ladder=change_log.OWN, entity_id=str(row.id),
        after=_snapshot(row), private_to=_private_to(row),
    ), undoes=logged.id)
