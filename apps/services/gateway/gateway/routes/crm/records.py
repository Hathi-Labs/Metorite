"""CRM · records — CRUD and the shared list contract for the four entities.

Spec: ``project-docs/specs/crm_app.md`` §4 (``records.py`` row).

    GET    /crm/{leads,deals,contacts,organizations}          → {rows, total}
    POST   /crm/{leads,deals,contacts,organizations}
    GET    /crm/<entity>/{id}
    PATCH  /crm/<entity>/{id}
    DELETE /crm/<entity>/{id}                                 → what cascaded
    GET    /crm/owners                                        → {owners}

``search_records`` is no route. The command bar's CRM provider calls it
(WS-53 CRM-X2), after the gates of this router.

**Every path here is written out literally**, one route per entity, rather than
served by a single ``/crm/{entity}`` template. That is not verbosity for its own
sake: a generic two-segment template would collide with
``PATCH /crm/activities/{id}``, and the resolution would be *route registration
order* — the exact trap ``routes/workflows/__init__.py`` documents. Explicit
paths make the package's import order irrelevant, so nothing here can break by
being alphabetised later.

The four handlers per verb are three lines each; the behaviour lives in the
shared ``_list`` / ``create_record`` / ``patch_record`` / ``delete_record``
functions below, so there is exactly one implementation of each rule.
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import name_match
from fastapi import Depends, Header, HTTPException, Query, Request
from gateway.routes.crm import flags, lead_points, places, recycle, touch
from gateway.routes.crm.core import (
    CLOSING_TYPES,
    CONTACTS,
    DEALS,
    LEADS,
    MAX_PAGE_SIZE,
    OPEN_LEAD_SQL,
    ORGANIZATIONS,
    ContactIn,
    CustomMerge,
    DealIn,
    Entity,
    ExtraFilterInput,
    LeadIn,
    ListQuery,
    ListResponse,
    OrganizationIn,
    _tenant_session,
    actor,
    assert_writable,
    attach_ext_urls,
    checked_uuid,
    clean_payload,
    clip_query,
    compute_lead_name,
    count_where,
    current_tenant,
    custom_pairs,
    deal_state_filter,
    default_pipeline_id,
    entry_probability,
    extra_filters,
    from_jsonb,
    has_column,
    hold_deal_place,
    insert_row,
    lead_name_is_derived,
    list_contract,
    load_pipeline_start_status,
    now,
    pipeline_takes_unset,
    place_pairs,
    record_zoho_tombstone,
    related_filters,
    related_hits,
    require_deal_pipeline,
    require_lead_pipeline,
    require_row,
    resolve_owner,
    router,
    row_to_dict,
    run_list,
    update_row,
    validate_source,
)
from gateway.routes.crm.field_studio import (
    attach_lookup_names,
    custom_for_create,
    custom_for_patch,
)
from gateway.routes.crm.pipeline import (
    ENTITY_TYPES,
    NO_EXISTING_RECORD,
    ORIGIN_LIVE,
    _require_entry_fields,
    apply_status_transition,
    entry_rules,
    record_entry,
)
from gateway.routes.crm.record_events import Staged
from gateway.routes.projects.core import require_precondition
from pydantic import BaseModel, Field
from sqlalchemy import text

#: What a caller reads when a query name or value holds a NUL (CRM-Q25c).
NUL_DETAIL = "A query name or value holds a NUL character."


def refuse_nul(pairs: Iterable[tuple[str, str]]) -> None:
    """A 422 for a NUL character in a query name or value (WS-53 CRM-Q25c).

    Postgres text holds no NUL, so asyncpg refuses one later, and the route
    answers 500. This is the ONE guard. Each CRM read that takes a query
    string calls it before any SQL: :class:`ListParams` (the four lists and
    the aggregate), ``export.ExportParams``, ``pipeline.get_pipeline``, the
    module list and :func:`search_records`. Do not write a second copy.
    Fence: ``tests/unit/test_crm_nul_guard_r8.py``.
    """
    for name, value in pairs:
        if "\x00" in name or "\x00" in value:
            raise HTTPException(status_code=422, detail=NUL_DETAIL)


def refuse_nul_tree(node: Any) -> None:
    """The one guard over a JSON body: every string key and value of the
    tree (WS-53 CRM-Z10d). ``json.dumps`` writes a NUL as the six characters
    ``\u0000``, so a dump would hide it. The walk reads the raw strings.
    """
    refuse_nul(_string_pairs(node))


def _string_pairs(node: Any) -> Iterable[tuple[str, str]]:
    if isinstance(node, str):
        yield ("", node)
    elif isinstance(node, dict):
        for key, val in node.items():
            yield (str(key), "")
            yield from _string_pairs(val)
    elif isinstance(node, (list, tuple)):
        for item in node:
            yield from _string_pairs(item)


#: The words of ``?near=`` and the mode of ``core.list_contract`` each names.
_NEAR_WORDS = {
    "": "", "false": "", "0": "", "no": "", "off": "",
    "true": "fallback", "1": "fallback", "yes": "fallback", "on": "fallback",
    "also": "also",
}


def near_mode(value: str | None) -> str:
    """The near mode of ``?near=`` (HRD-18a): ``""``, ``fallback`` or ``also``.
    Any other word is a 422, never a silent default."""
    word = str(value or "").strip().lower()
    if word not in _NEAR_WORDS:
        raise HTTPException(status_code=422, detail="'near' is true, false or also.")
    return _NEAR_WORDS[word]


class ListParams:
    """The list contract's query parameters — declared once, bound four times.

    A FastAPI class dependency rather than eight repeated parameters per
    handler: the contract is supposed to be the same for every entity, and the
    way that stops being true is one endpoint quietly growing a different cap.
    ``page_size``'s ceiling is enforced here by ``le=``, so a caller asking for
    10 000 rows gets a 422 rather than a slow answer.
    """

    def __init__(
        self,
        q: str | None = None,
        sort: str | None = None,
        direction: str = Query("desc", alias="dir"),
        page: int = Query(1, ge=1),
        page_size: int = Query(50, ge=1, le=MAX_PAGE_SIZE),
        status_id: str | None = None,
        owner: str | None = None,
        source: str | None = None,
        include_converted: bool = False,
        pipeline_id: str | None = None,
        company_id: str | None = None,
        contact_id: str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        updated_from: str | None = None,
        updated_to: str | None = None,
        close_from: str | None = None,
        close_to: str | None = None,
        closed_from: str | None = None,
        closed_to: str | None = None,
        state: str | None = None,
        near: str | None = None,
        request: Request = None,  # type: ignore[assignment]
    ) -> None:
        # CRM-Q25c: each name and value, before any of them reaches SQL.
        if request is not None:
            refuse_nul(request.query_params.multi_items())
        self.q = q
        #: HRD-18a: ``near=true`` answers the near spellings when ``q`` finds
        #: no row, each row with ``near: true``. ``near=also`` adds them after
        #: the exact rows too. The chat's ``search_crm`` asks for ``also``.
        #: The list screen, the export and the aggregate ask for none.
        self.near = near_mode(near)
        self.sort = sort
        self.direction = direction
        self.page = page
        self.page_size = page_size
        self.status_id = status_id
        self.owner = owner
        self.source = source
        self.include_converted = include_converted
        #: Deals (WS-53 CRM-Q2), and leads (CRM-M4b: a lead pipeline, or ``none``).
        #: With none, a list behaves as it always did.
        self.pipeline_id = pipeline_id
        self.company_id = company_id
        self.contact_id = contact_id
        #: CRM-Q8. ISO dates. A bad one is a 422 before any SQL.
        self.created_from = created_from
        self.created_to = created_to
        self.updated_from = updated_from
        self.updated_to = updated_to
        #: Deals only.
        self.close_from = close_from
        self.close_to = close_to
        #: Deals only (AH-4, ``navigation_shell.md`` §4.6.9a). ``closed_*``
        #: ranges ``closed_at`` by day in the CRM zone. ``state`` is ``open``
        #: or ``won`` (``core.deal_state_filter``). The CRM Home links here.
        self.closed_from = closed_from
        self.closed_to = closed_to
        self.state = state
        #: ``custom.<key>=<value>`` and ``custom.<key>.in=a,b``, read off the
        #: request because the key names are not known up front.
        self.custom = tuple(custom_pairs(request.query_params if request else None))
        #: CRX 11a: ``place.country``, ``place.state``, ``place.city`` and
        #: ``place=none``, read off the request as ``custom`` is. Off the flag
        #: ``places.list_filters`` takes none of them.
        self.place = tuple(place_pairs(request.query_params if request else None))


class DeleteResponse(BaseModel):
    """R7/R8 — a destructive route says what it destroyed, per table."""

    deleted: str
    entity: str
    cascaded: dict[str, int]
    #: WS-26b — true when this record had a Zoho twin and a
    #: ``crm_zoho_tombstones`` row was written, so the next sync cycle will
    #: delete it there too. The caller is told the deletion leaves this app.
    zoho_delete_queued: bool = False
    #: CRX 6d (task 6114): the row of the Recycle bin, for the Undo. Absent when
    #: nothing was kept, so an org off the flag gets the answer of before.
    recycle_id: str | None = Field(default=None, exclude_if=lambda value: value is None)


# ── Shared behaviour ────────────────────────────────────────────────────────

async def _list(
    entity: Entity, params: ListParams, user: Any = None,
) -> ListResponse:
    async with _tenant_session() as db:
        points_on = entity is LEADS and flags.lead_points_allowed(
            getattr(user, "organization_id", None))
        if points_on and params.sort == lead_points.SORT_KEY:
            query, found = await _best_first(db, params, user)
        else:
            query = await list_query(db, entity, params, user, near=params.near)
            found = await run_list(db, entity, query)
        if points_on:
            # CRX 10c: the points of each lead of this page, one read of the facts.
            scores = await lead_points.score_leads(
                db, [str(r["id"]) for r in found.rows if r.get("id")], user)
            lead_points.attach(found.rows, scores)
        # CRX 2b: the stored values that a filter on a value group counted.
        from gateway.routes.crm.value_groups import counted_of

        found.matched = counted_of(query.params) or None
        # CRM-C4a: the live name of each lookup value, one query for each
        # target entity.
        await attach_lookup_names(db, entity.slug, found.rows)
        # CRX 11a: the place of each row of the page, one read, on the flag only.
        await places.attach(db, entity, found.rows)
        return found


async def _best_first(
    db: Any, params: ListParams, user: Any,
) -> tuple[ListQuery, ListResponse]:
    """The Leads list, sorted by points (CRX 10c). The filters are the ones of the list.

    It reads the ids that the filters match (newest first, at most
    ``lead_points.MAX_RANKED``), scores them in ONE read of the facts, ranks them in
    code, and reads the rows of the page. A lead with no score goes last.
    """
    flat = copy.copy(params)
    flat.sort, flat.direction = None, "desc"
    query = await list_query(db, LEADS, flat, user)
    ids = [str(r.id) for r in (await db.execute(
        text(f"SELECT id FROM crm_leads{query.where} ORDER BY created_at DESC NULLS LAST, id DESC "
             f"LIMIT {lead_points.MAX_RANKED}"), query.params)).fetchall()]
    scores = await lead_points.score_leads(db, ids, user)
    ranked = lead_points.rank(ids, scores, direction=params.direction)
    page = ranked[query.offset:query.offset + query.limit]
    found = await run_list(db, LEADS, ListQuery(
        where=" WHERE id = ANY(CAST(:page_ids AS uuid[]))",
        order_by="created_at DESC NULLS LAST, id DESC", limit=max(1, len(page)), offset=0,
        params={"page_ids": page},
    ))
    place = {i: n for n, i in enumerate(page)}
    found.rows.sort(key=lambda r: place.get(str(r["id"]), len(page)))
    # The total is the true count, as the default sort gives it. Only the ranking is capped.
    if len(ids) >= lead_points.MAX_RANKED:
        found.total = int((await db.execute(
            text(f"SELECT count(*) FROM crm_leads{query.where}"), query.params)).scalar() or 0)
        if found.total > len(ids):
            found.ranked_cap = lead_points.MAX_RANKED
    else:
        found.total = len(ids)
    return query, found


async def list_query(
    db: Any, entity: Entity, params: Any, user: Any = None, *, near: str = "",
) -> ListQuery:
    """The ONE builder of a list's WHERE clause and its bound values.

    *params* is a :class:`ListParams` or an ``export.ExportParams``. The list
    routes, ``export.py`` and ``aggregate.py`` (WS-53 CRM-C7) all call it, so
    an export and an aggregate cover exactly the rows that the list with the
    same filters shows. Do not copy a filter into a caller.

    ``near`` adds the near pass of HRD-18a (``core.list_contract``). Only
    :func:`_list` passes it, so an export and an aggregate stay exact.
    """
    extra: tuple[str, ...] = ()
    if entity.hides_converted and not params.include_converted:
        # §3.3/B6 — a lead is "converted" while the deal it became still
        # exists. Keying on converted_at instead would strand the lead
        # invisibly forever if that deal were deleted (the FK SET-NULLs the
        # link; the timestamp survives as history).
        extra = (OPEN_LEAD_SQL,)
    extra_params: dict[str, Any] = {}
    related_where, related_params = related_filters(
        entity, company_id=params.company_id, contact_id=params.contact_id,
    )
    extra = (*extra, *related_where)
    extra_params.update(related_params)
    # AH-4: `getattr` keeps a caller whose params predate `state` and `closed_*`.
    state_where, state_params = deal_state_filter(entity, getattr(params, "state", None))
    extra = (*extra, *state_where)
    extra_params.update(state_params)
    owner = resolve_owner(params.owner, user)
    # CRM-Q8: the date ranges and the custom field filters. They validate
    # first, so a bad value is a 422 before the list query runs.
    more_where, more_params = await extra_filters(
        db, entity, ExtraFilterInput(
            created_from=params.created_from, created_to=params.created_to,
            updated_from=params.updated_from, updated_to=params.updated_to,
            close_from=params.close_from, close_to=params.close_to,
            closed_from=getattr(params, "closed_from", None),
            closed_to=getattr(params, "closed_to", None),
            custom=params.custom,
            # CRX 11a: `getattr` keeps a caller whose params predate the place.
            place=getattr(params, "place", ()),
        ),
    )
    # HRD-18a: the related names, read once for the count and the page.
    related = await related_hits(db, entity, params.q)
    return list_contract(
        entity,
        q=params.q, sort=params.sort, direction=params.direction,
        page=params.page, page_size=params.page_size,
        status_id=params.status_id, owner=owner, source=params.source,
        pipeline_id=params.pipeline_id,
        pipeline_takes_unset=(
            entity is DEALS and await pipeline_takes_unset(db, params.pipeline_id)
        ),
        extra_where=(*extra, *more_where),
        extra_params={**extra_params, **more_params},
        near=near,
        related=related,
    )


async def _get(entity: Entity, record_id: str) -> dict:
    async with _tenant_session() as db:
        row = await require_row(db, entity.table, record_id, entity.label)
        wired = row_to_dict(row, entity.model)
        await attach_ext_urls(db, entity.table, [wired])
        await attach_lookup_names(db, entity.slug, [wired])
        # CRX 2a: where a lead or a deal came from. No key for an org off the flag.
        await touch.attach(db, current_tenant(), entity, row, wired)
        # CRX 11a: the place, or the place of a deal's company. No key off the flag.
        await places.attach(db, entity, [wired])
        return wired


async def _resolve_pipeline(db: Any, entity: Entity, values: dict[str, Any]) -> None:
    """A deal names an existing pipeline, or joins the default one (CRM-Q2).

    A lead may name a lead pipeline (CRM-M4b). With none, it stays on the
    default lead list.

    A stated ``pipeline_id`` must be a pipeline of this organization, else 404.
    With none stated on a create, the deal joins the default pipeline when the
    organization has one. An organization with no pipeline leaves it ``None``.
    """
    stated = values.get("pipeline_id")
    if entity is DEALS and isinstance(stated, str) and not stated.strip():
        # An empty text is no id, and the column refuses it with a fault.
        raise HTTPException(status_code=422, detail={
            "code": "pipeline_invalid", "message": "Give the id of a pipeline, or null for none."})
    if entity is LEADS and stated:
        await require_lead_pipeline(db, checked_uuid(str(stated), "pipeline_id"))
    if entity is not DEALS:
        return
    if stated:
        # CRM-M4a: a lead pipeline is never the pipeline of a deal.
        await require_deal_pipeline(db, str(stated))
    elif "pipeline_id" not in values:
        found = await default_pipeline_id(db)
        if found:
            values["pipeline_id"] = found


async def _check_stage_in_pipeline(
    db: Any, pipeline_id: Any, status_id: Any, *, lead: bool = False,
) -> None:
    """422 ``stage_not_in_pipeline`` when a pipeline lists stages and the deal's
    stage is not one of them. A pipeline with no listed stage allows any.
    *lead*: the status of a new lead in its lead pipeline (CRM-M4b)."""
    words = ("This status is not in the lead's pipeline." if lead
             else "This stage is not in the deal's pipeline.")
    if not lead:
        # CRM-M3c: hold the place before the read, so no removal lands between
        # this check and the write.
        held = await hold_deal_place(db, pipeline_id, status_id)
        if not held and not pipeline_id:
            # The default board shows a deal with no pipeline, so its stages count.
            pipeline_id = await default_pipeline_id(db)
            words = "This stage is not on the board of the default pipeline."
    if not pipeline_id or not status_id:
        return
    row = (await db.execute(
        text(
            "SELECT count(*) AS total, "
            "count(*) FILTER (WHERE status_id = CAST(:s AS uuid)) AS hit "
            f"FROM {'crm_lead_pipeline_stages' if lead else 'crm_pipeline_stages'} "
            "WHERE pipeline_id = CAST(:p AS uuid)"
        ),
        {"p": str(pipeline_id), "s": str(status_id)},
    )).first()
    if row is not None and int(row.total or 0) and not int(row.hit or 0):
        raise HTTPException(status_code=422, detail={
            "code": "stage_not_in_pipeline",
            "message": words,
        })


async def _resolve_status(
    db: Any, entity: Entity, values: dict[str, Any],
    *, custom: dict[str, Any] | None = None,
) -> Any | None:
    """The status a new record starts in, plus the rules that ride on it.

    A record created straight into a ``lost``-type status needs a lost reason
    for the same reason a transition into one does — the gate belongs to the
    status, not to the verb that reached it. That doctrine is scoped to the
    TERMINAL case and stays there: a deal is lost or it is not, however it got
    there.

    **Entry requirements are the other shape, and they are applied only when
    the caller CHOSE the stage** (WS-26h2 / **D-CRM-13**). ``chosen`` is that
    distinction, and it is the whole rule: a ``status_id`` in the body is a
    claim that this deal has EARNED its way into that lane and is checked;
    a stage that came from :func:`load_default_status` is where deals start,
    has been claimed by nobody, and is never gated. Without that condition a
    requirement on the default lane would 422 ``QuickCreateModal`` (which sends
    no ``status_id``) and every lead conversion (``ConvertDeal`` has no such
    field) — and ``company_id`` is requirable while neither surface can
    supply one, so those leads would become permanently unconvertible.

    The permissive direction is deliberate and cheaply reversible: deleting the
    ``if chosen`` condition yields the strict rule. The reverse is not.

    CRX 9d: *custom* is the ``custom`` object of the body. The rules of the
    stage (``pipeline.entry_rules``) read it, so a field that the company made
    can satisfy its rule on the create too.
    """
    if not entity.status_table:
        return None
    chosen = values.get("status_id")
    status = (
        await require_row(db, entity.status_table, str(chosen), "Status")
        if chosen
        else await load_pipeline_start_status(
            db, entity.status_table, values.get("pipeline_id"),
        )
    )
    if status.type == "lost" and not values.get("lost_reason_id"):
        raise HTTPException(
            status_code=422,
            detail=(
                f"'{status.name}' is a lost-type status: a lost_reason_id is "
                "required to create a record in it."
            ),
        )
    if chosen:
        # Beside the lost refusal and in the same order as the move path, so a
        # stage that is both lost-type and gated answers the lost question
        # first. `values` is the caller's own body — including the
        # `owner_email` default `create_record` has already applied — so the
        # requirement is judged on the state this write will LEAVE, and there
        # is no stored row to fall back to.
        _require_entry_fields(
            status, NO_EXISTING_RECORD, values,
            rules=await entry_rules(db, entity, status), custom=custom or {},
        )
    values["status_id"] = str(status.id)
    if has_column(entity, "probability") and values.get("probability") is None:
        # §3.4 — a deal with no stated probability inherits its stage's default.
        # CRM-M3b: the default of the stage in the deal's pipeline.
        values["probability"] = await entry_probability(
            db, status, values.get("pipeline_id"),
        )
    if (
        status.type in CLOSING_TYPES
        and has_column(entity, "closed_at")
        and not values.get("closed_at")
    ):
        # §3.6 — entering a won/lost status stamps closed_at, and creating a
        # record directly in one IS entering it (same reach as the lost gate).
        values["closed_at"] = now()
    return status


async def _rule_owner(db: Any, values: dict[str, Any]) -> None:
    """CRX 10b: the owner of a new lead by the rules of its lead list, and why.
    With the org off ``CRM_LEAD_ASSIGN_ORGS``, or no rule that fits, the values
    stay as they are. The import is here, because ``assign`` imports this module."""
    from gateway.routes.crm.assign import pick_owner

    pick = await pick_owner(db, current_tenant(), pipeline_id=values.get("pipeline_id"),
                            lead=values)
    if pick is not None:
        values["owner_email"] = pick.email
        values["owner_reason"] = pick.reason


async def create_record(
    entity: Entity, payload: BaseModel, user: UserContext, *, system: bool = False,
) -> dict:
    """Create one record.

    ``system=True`` is for a platform writer, such as the auto-lead step. It
    fills the custom defaults and skips "required" (CRM-C4a, owner decision
    of review round 1). A route never passes it.
    """
    values = clean_payload(payload)
    # CRM-C4a: `custom` is checked against the field definitions below, in
    # the session, and never written as the caller sent it.
    given_custom = values.pop("custom", None)
    # CRX 11a: the place leaves the values first, so each check reads the keys
    # of before the slice. `places.resolve` gives its columns on the flag only.
    given_place = places.take(values)
    validate_source(values)
    missing = [
        name for name in entity.required
        if not str(values.get(name) or "").strip()
    ]
    if missing:
        raise HTTPException(
            status_code=422,
            detail=f"Missing required field(s) for {entity.slug}: {missing}.",
        )
    if entity is LEADS:
        values["lead_name"] = compute_lead_name(values)
    # An explicit `null` is "deliberately unassigned" and is left alone;
    # only an ABSENT owner defaults to the person creating the record, because
    # an unassigned record is nobody's follow-up and the `owner` filter would
    # have nothing to match.
    # CRX 10b: an owner that the maker named always wins, so only a lead with
    # no owner in the body asks the rules (`assign.pick_owner`).
    owner_named = "owner_email" in values
    values.setdefault("owner_email", actor(user))
    staged = Staged("system" if system else "member")

    async with _tenant_session() as db:
        await assert_writable(
            db, current_tenant(), entity, values, creating=True,
        )
        chosen_stage = values.get("status_id")
        await _resolve_pipeline(db, entity, values)
        if entity is LEADS and not owner_named:
            await _rule_owner(db, values)
        if entity is DEALS and chosen_stage:
            await _check_stage_in_pipeline(db, values.get("pipeline_id"), chosen_stage)
        if entity is LEADS and chosen_stage:
            await _check_stage_in_pipeline(
                db, values.get("pipeline_id"), chosen_stage, lead=True)
        await _resolve_status(db, entity, values, custom=given_custom)
        # CRM-C4a (§20.7 item 5): each value checked against its field, the
        # defaults filled, and each required field present, or 422.
        custom = await custom_for_create(db, entity.slug, given_custom, system=system)
        if custom:
            values["custom"] = custom
        values.update(await places.resolve(
            db, entity, given_place, custom=custom or None, custom_changed=bool(custom)))
        row = await insert_row(db, entity.table, values)
        if entity.slug in ENTITY_TYPES:
            # CRX 4a: the entry row of a new lead or deal, in this transaction.
            await record_entry(db, entity, row, actor=actor(user), origin=ORIGIN_LIVE)
            # CRX 4b: the event is noted here and sent after the commit.
            if entity is LEADS:
                await staged.lead(db, row)
            else:
                await staged.deal(db, row)
        out = row_to_dict(row, entity.model)
        await places.attach_written(db, entity, row, out)
    await staged.send()
    return out


async def patch_record(
    entity: Entity, record_id: str, payload: BaseModel, user: UserContext,
    *, if_match: str | None = None, within: Any = None,
) -> dict:
    """Update a record. A body that moves ``status_id`` is a status TRANSITION.

    Which is why this delegates to ``pipeline.apply_status_transition`` rather
    than writing the column: the transition's three effects (dwell log, timeline
    activity, re-stamped clock) are the pipeline's semantics and must not depend
    on which endpoint moved the record.

    HRD-10c (``chat_failure_modes.md`` §6): *if_match* is the ``If-Match``
    header, the ``updated_at`` of the read that the caller showed. The check
    is ``projects.core.require_precondition``, imported and never copied: a
    record that changed since that read is 412 ``precondition_failed`` with
    ``detail.current``, before any write. With a header, the row is read
    ``FOR UPDATE``, so no other write lands between the check and this write.
    With no header, the statements are the statements of before.

    CRX 6c: *within* is the session of a caller that changes many records in one
    transaction (``bulk_edit.py``). Such a caller moves no stage, because the
    events of a move leave after the commit, and this function does not see it.
    """
    values = clean_payload(payload)
    if within is not None and "status_id" in values:
        raise ValueError("a write in the caller's session moves no stage")
    given_custom = values.pop("custom", None)
    # CRX 11a: the place leaves the values first (see `create_record`).
    given_place = places.take(values)
    validate_source(values)
    # An endpoint called DIRECTLY gets FastAPI's sentinel, not a string. Only a
    # string is a header (see `require_precondition`).
    guarded = isinstance(if_match, str)
    staged = Staged()
    moved: list[dict[str, Any]] = []
    own = contextlib.nullcontext(within) if within is not None else _tenant_session()
    async with own as db:
        record = await require_row(db, entity.table, record_id, entity.label, lock=guarded)
        if guarded:
            require_precondition(record, if_match, row_to_dict(record, entity.model))
        await assert_writable(
            db, current_tenant(), entity, values, row=record,
        )
        if entity is LEADS and "pipeline_id" in values:
            _keep_lead_pipeline(record, values)
        merge: CustomMerge | None = None
        if given_custom:
            # CRM-C4a (§20.7 item 5): checked before any other write, so a bad
            # value moves no stage. One statement merges per key later, and a
            # key that the PATCH does not name keeps its value.
            stored = from_jsonb(getattr(record, "custom", None))
            put, drop = await custom_for_patch(
                db, entity.slug, given_custom, stored if isinstance(stored, dict) else {},
            )
            merge = CustomMerge(put=put, drop=drop)
        if values.get("pipeline_id") is not None:
            await _resolve_pipeline(db, entity, values)
        # Only a CHANGE is checked: a new stage, or a new pipeline. A deal that
        # keeps its stage is never refused for it.
        stage_changes = (
            values.get("status_id") is not None
            and str(values["status_id"]) != str(getattr(record, "status_id", "") or "")
        )
        pipeline_changes = "pipeline_id" in values and (
            str(values["pipeline_id"] or "") != str(getattr(record, "pipeline_id", "") or ""))
        if entity is DEALS and (pipeline_changes or stage_changes):
            await _check_stage_in_pipeline(
                db,
                values.get("pipeline_id", getattr(record, "pipeline_id", None)),
                values.get("status_id", getattr(record, "status_id", None)),
            )
        wanted = values.get("status_id")
        if wanted and str(getattr(record, "status_id", "") or "") != str(wanted):
            values.update(await apply_status_transition(
                db, entity, record,
                new_status_id=str(wanted), patch=values, actor_email=actor(user),
                moved=moved, custom=merge,
            ))
            await staged.moves(db, record_id, moved)  # CRX 4b: sent after the commit
        if entity is LEADS:
            _recompute_lead_name(record, values)
        if merge is not None and (merge.put or merge.drop):
            values["custom"] = merge
        # CRX 11a: the place columns, after the custom merge, so a GSTIN that
        # this PATCH writes can fill the state. `{}` off the flag.
        values.update(await places.resolve(
            db, entity, given_place, row=record,
            custom=_merged_custom(record, merge),
            custom_changed=merge is not None and bool(merge.put or merge.drop),
        ))
        if not values:
            out = row_to_dict(record, entity.model)
            await places.attach_written(db, entity, record, out)
        else:
            row = await update_row(db, entity.table, record_id, values)
            out = row_to_dict(row, entity.model)
            await places.attach_written(db, entity, row, out)
    await staged.send()
    return out


def _merged_custom(record: Any, merge: CustomMerge | None) -> dict[str, Any]:
    """The custom map of *record* after *merge*: the put keys over the stored
    ones, less the dropped keys (CRX 11a reads a GSTIN from it)."""
    stored = from_jsonb(getattr(record, "custom", None))
    out = dict(stored) if isinstance(stored, dict) else {}
    if merge is not None:
        out.update(merge.put)
        for key in merge.drop:
            out.pop(key, None)
    return out


def _keep_lead_pipeline(record: Any, values: dict[str, Any]) -> None:
    """A lead keeps the lead pipeline it was made in (CRM-M4b). The same value
    is no change. Another one is a 422, because no rule says which status the
    lead would take there."""
    asked = str(values.pop("pipeline_id") or "").strip().lower()
    held = str(getattr(record, "pipeline_id", None) or "").lower()
    if asked != held:
        raise HTTPException(status_code=422, detail={
            "code": "lead_pipeline_fixed",
            "message": "A lead keeps the lead pipeline it was made in.",
        })


#: The lead fields the display name is derived from. Touching any of them may
#: re-derive it; touching none of them never does.
_LEAD_NAME_INPUTS = frozenset(
    {"first_name", "last_name", "organization_name", "email", "lead_name"}
)


def _recompute_lead_name(record: Any, values: dict[str, Any]) -> None:
    """Keep ``lead_name`` in step with the fields it is derived FROM — unless
    somebody typed it.

    Three cases, and the third is the one WS-26c dw 3 exists to fix:

    * the body sets ``lead_name`` → that is the name, blank-guarded by the
      fallback chain;
    * the body moves a name input and the stored name is still the chain's own
      output → re-derive, so renaming a lead's company renames the lead;
    * the body moves a name input but the stored name was hand-edited → leave
      it. Correcting a lead's email address must not silently rename
      "Ravi (Bosch, via Anil)" back to "ravi".
    """
    if not (_LEAD_NAME_INPUTS & values.keys()):
        return
    current = row_to_dict(record, LEADS.model)
    merged = {**current, **values}
    if "lead_name" not in values:
        if not lead_name_is_derived(current):
            return
        # Blank the stored name so the fallback chain actually re-derives
        # rather than returning the value it is supposed to be replacing.
        merged["lead_name"] = None
    values["lead_name"] = compute_lead_name(merged)


async def delete_record(
    entity: Entity, record_id: str, user: UserContext,
) -> DeleteResponse:
    """Delete a record and report what Postgres took with it.

    The counts are read BEFORE the delete, in the same transaction: afterwards
    the rows are gone and the honest number is unobtainable. R7/R8 — "deleted"
    with no blast radius is the response that hides a cascade.

    A record with a ``zoho_id`` also leaves a ``crm_zoho_tombstones`` row
    **inside this transaction** (§7.1). Same reason as the counts, one step
    further: after the DELETE the ``zoho_id`` the sync needs to propagate the
    deletion upstream no longer exists anywhere, and a delete that rolls back
    must not leave a tombstone that would delete a live Zoho record.
    """
    async with _tenant_session() as db:
        # CRX 6d: the bin copies the record, so it holds the row to the commit.
        binned = flags.recycle_bin_allowed(current_tenant())
        record = await require_row(db, entity.table, record_id, entity.label, lock=binned)
        await assert_writable(db, current_tenant(), entity, None, row=record)
        cascaded: dict[str, int] = {}
        for table, column in entity.cascades:
            cascaded[table] = await count_where(db, table, column, record_id)
        queued = await record_zoho_tombstone(
            db, entity, record, deleted_by=actor(user),
        )
        # Before the line below, so the bin holds the touches that it clears.
        recycle_id = await recycle.keep(db, entity, record, who=actor(user))
        if entity is LEADS:
            # CRX 2a (DPDP): the touch that the deals of this lead copied.
            await touch.clear_copies(db, record)
        await db.execute(
            text(f"DELETE FROM {entity.table} WHERE id = CAST(:id AS uuid)"),
            {"id": record_id},
        )
        if recycle_id is None:
            # CRX 6e: the bin holds no copy, so no restore needs the tags. `tags`
            # imports this module, so the import is here. CRX 10g-1: the same for
            # the quotes of a deal. It is after the delete, so a new quote that held
            # the deal is there to remove.
            from gateway.routes.crm import quotes, tags

            await tags.forget(db, entity.slug, [record_id])
            await quotes.forget(db, entity.slug, [record_id])
        return DeleteResponse(
            deleted=record_id, entity=entity.slug, cascaded=cascaded,
            zoho_delete_queued=queued, recycle_id=recycle_id,
        )


# ── Owners (WS-53 CRM-X1) ──────────────────────────────────────────────────

#: The most owners one answer holds.
MAX_OWNERS = 500

#: The member rule of the owner list: an ``app_user`` row that is active. The
#: owner check of a web form reads the same rule (``forms.py``, CRM-FORMS S2).
ACTIVE_MEMBER_RULE = "COALESCE(status, 'active') = 'active'"

#: The active members of the tenant, then each record owner that no active
#: member holds. ``app_user`` and the four CRM tables force row level
#: security, so the bound session reads the caller's tenant only. The member
#: rule is the one ``rooms._directory`` uses.
_OWNERS_SQL = f"""
WITH members AS (
    SELECT email, display_name AS name FROM app_user
    WHERE {ACTIVE_MEMBER_RULE}
),
record_owners AS (
    SELECT DISTINCT lower(owner_email) AS email FROM (
        SELECT owner_email FROM crm_leads
        UNION ALL SELECT owner_email FROM crm_deals
        UNION ALL SELECT owner_email FROM crm_contacts
        UNION ALL SELECT owner_email FROM crm_companies
    ) o
    WHERE btrim(COALESCE(owner_email, '')) <> ''
)
SELECT email, name, member FROM (
    SELECT email, name, true AS member FROM members
    UNION ALL
    SELECT r.email, NULL AS name, false AS member FROM record_owners r
    WHERE NOT EXISTS (SELECT 1 FROM members m WHERE lower(m.email) = r.email)
) owners
ORDER BY lower(name) NULLS LAST, lower(email)
LIMIT :limit
"""


class OwnerModel(BaseModel):
    """One choice of the owner filter. It holds nothing else (R5)."""

    email: str
    name: str | None = None
    member: bool


class OwnersResponse(BaseModel):
    owners: list[OwnerModel]


@router.get("/owners", response_model=OwnersResponse)
async def list_owners(
    user: UserContext = Depends(get_current_user),
) -> OwnersResponse:
    """Each owner the filter offers, for the caller's tenant only.

    A CRM route and not the member list of Chat, for two reasons: that list
    needs ``feature:chat``, and it cannot name a Zoho owner who is not a
    member. The router's kill switch, ``feature:crm`` and the access rule
    apply here as on every ``/crm`` route.
    """
    async with _tenant_session() as db:
        rows = (await db.execute(text(_OWNERS_SQL), {"limit": MAX_OWNERS})).fetchall()
    return OwnersResponse(owners=[
        OwnerModel(email=r.email, name=r.name, member=bool(r.member)) for r in rows
    ])


# ── The shell's search (WS-53 CRM-X2) ──────────────────────────────────────

#: The entities the command bar searches, and the kind each one names in the
#: answer. The order breaks a tie of ``last_activity_at``.
SEARCH_KINDS: tuple[tuple[Entity, str], ...] = (
    (DEALS, "deal"), (LEADS, "lead"), (CONTACTS, "contact"), (ORGANIZATIONS, "company"),
)


async def search_records(
    user: UserContext, q: str, limit: int,
) -> list[tuple[str, dict[str, Any]]]:
    """The records that match *q*, newest activity first, as ``(kind, row)``.

    Spec: ``crm_platform.md`` §19.6 and §19.10. The command bar's CRM provider
    (``routes/shell/search.py::_crm``) calls it after the CRM router's gates,
    so it writes no SQL of its own. Each entity is read with the list contract
    of its route: the same ``?q=`` match, and the converted-lead rule of
    ``_list``. The reads share one ``_tenant_session()``, so row level
    security keeps them in the caller's tenant.

    ⚠️ It builds no ``ListParams``. That class declares its defaults with
    ``Query(...)``, so a direct call that leaves out an argument passes the
    ``Query`` object itself. It also reads no next activity and no count
    (``rows_only``), because the bar has 1.5 seconds for every app.

    A query over ``core.MAX_Q_CHARS`` characters is cut at a word bound
    (``core.clip_query``), so the company search, which takes 300, still
    asks the CRM. A list route answers 422 for the same query.
    """
    refuse_nul([("q", q or "")])
    words = clip_query(q)
    if not words:
        return []
    found: list[tuple[str, dict[str, Any]]] = []
    async with _tenant_session() as db:
        for entity, kind in SEARCH_KINDS:
            query = list_contract(
                entity,
                q=words, sort="last_activity_at", direction="desc",
                page=1, page_size=limit,
                extra_where=(OPEN_LEAD_SQL,) if entity.hides_converted else (),
                related=await related_hits(db, entity, words),
            )
            answer = await run_list(db, entity, query, rows_only=True)
            found += [(kind, row) for row in answer.rows]
    # Newest first. A record with no activity yet goes last. `sort` is stable,
    # so a tie keeps the order of `SEARCH_KINDS`.
    found.sort(key=lambda pair: _activity_instant(pair[1]), reverse=True)
    return found[:limit]


#: The names that the near lookup of the company search reads (HRD-18b,
#: ``find_engine.md`` §4.3): each person, company and deal name, newest
#: activity first, at most ``name_match.NEAR_VOCABULARY`` rows of each table.
#: A converted lead is in: its deal still matches its name (``DEALS``
#: ``related_search``). Every text is a constant of this module.
NEAR_NAME_SQL: tuple[str, ...] = tuple(
    f"SELECT {name} AS name FROM {table} "
    "ORDER BY last_activity_at DESC NULLS LAST, id LIMIT :cap"
    for table, name in (
        ("crm_leads", "lead_name"),
        ("crm_contacts", "concat_ws(' ', first_name, last_name)"),
        ("crm_companies", "name"),
        ("crm_deals", "name"),
    )
)


async def near_names(
    user: UserContext, words: list[str], k: int,
) -> dict[str, list[name_match.NearName]]:
    """The CRM names near each of *words*, for the company search (HRD-18b).

    No route: ``retrieval/sources.py`` calls it after the CRM router's kill
    switch and access rule, as it calls :func:`search_records`. The reads
    share one ``_tenant_session()``, so row level security keeps them in the
    caller's tenant. ``acb_common.name_match`` scores every word of every
    name in Python, off the event loop. No raw SQL floor stands before it, so
    Laxmi finds «Lakshmi» (F1 of task 3226).
    """
    refuse_nul([("q", " ".join(words))])
    names: list[str] = []
    async with _tenant_session() as db:
        for sql in NEAR_NAME_SQL:
            rows = (await db.execute(
                text(sql), {"cap": name_match.NEAR_VOCABULARY},
            )).fetchall()
            names += [str(r.name) for r in rows if r.name]
    return await asyncio.to_thread(
        name_match.near_lookup, words, names, k, deadline=name_match.scoring_deadline())


# ── The related records of the company search (FIND-3) ──────────────────────
# ``find_engine.md`` §3.1 rung 4 and §4.3. No route: ``retrieval/sources.py``
# calls these after the CRM router's gates, with ids that it checked as UUIDs.
# Each read gives ids and addresses only, never a name or a note. Each text
# is a constant of this module. The reads share one ``_tenant_session()``, so
# FORCE RLS keeps each in the caller's tenant. The edge and key names are the
# codes of ``acb_common.edge_vocabulary.EDGES`` and ``find.KEYS``. The step drops any
# other code.

#: The contacts of each deal: the primary contact first, then the newest.
_DEAL_CONTACTS_SQL = (
    "SELECT x.deal_id, x.id, x.email FROM (SELECT dc.deal_id, c.id, "
    "lower(btrim(c.email)) AS email, row_number() OVER (PARTITION BY dc.deal_id "
    "ORDER BY dc.is_primary DESC NULLS LAST, c.last_activity_at DESC NULLS LAST, c.id) AS n "
    "FROM crm_deal_contacts dc JOIN crm_contacts c ON c.id = dc.contact_id "
    "WHERE dc.deal_id = ANY(CAST(:ids AS uuid[]))) x WHERE x.n <= :per "
    "ORDER BY x.deal_id, x.n"
)
#: The source lead of each deal: the lead that converted into it, or the lead
#: that it names (the rule of ``DEALS.related_search``).
_DEAL_LEADS_SQL = (
    "SELECT x.deal_id, x.id, x.email FROM (SELECT d.id AS deal_id, l.id, "
    "lower(btrim(l.email)) AS email, row_number() OVER (PARTITION BY d.id "
    "ORDER BY l.converted_at DESC NULLS LAST, l.id) AS n "
    "FROM crm_deals d JOIN crm_leads l ON l.converted_deal_id = d.id OR l.id = d.lead_id "
    "WHERE d.id = ANY(CAST(:ids AS uuid[]))) x WHERE x.n <= :per ORDER BY x.deal_id, x.n"
)
#: The company of each deal.
_DEAL_COMPANY_SQL = (
    "SELECT id AS deal_id, company_id FROM crm_deals "
    "WHERE id = ANY(CAST(:ids AS uuid[])) AND company_id IS NOT NULL ORDER BY id"
)
#: The deals of each company, the newest activity first.
_COMPANY_DEALS_SQL = (
    "SELECT x.company_id, x.id FROM (SELECT company_id, id, row_number() OVER ("
    "PARTITION BY company_id ORDER BY last_activity_at DESC NULLS LAST, id) AS n "
    "FROM crm_deals WHERE company_id = ANY(CAST(:ids AS uuid[]))) x "
    "WHERE x.n <= :per ORDER BY x.company_id, x.n"
)
#: The address of each lead and of each contact. ``crm_companies.email`` is
#: never read: many companies write a free-mail address there (KG-5).
_ADDRESS_SQL: dict[str, str] = {
    "lead": "SELECT id, lower(btrim(email)) AS email FROM crm_leads "
            "WHERE id = ANY(CAST(:ids AS uuid[])) ORDER BY id",
    "contact": "SELECT id, lower(btrim(email)) AS email FROM crm_contacts "
               "WHERE id = ANY(CAST(:ids AS uuid[])) ORDER BY id",
}
#: The most characters of an address that the step carries.
_ADDRESS_MAX = 254


def _address_link(kind: str, record_id: Any, email: Any) -> list[tuple[str, str, str]]:
    """The key of one stored address, or nothing for a value that is no
    address: one ``@`` with text on each side, and no space."""
    value = str(email or "")
    local, at, host = value.partition("@")
    if not at or not local or "." not in host or "@" in host or len(value) > _ADDRESS_MAX \
            or any(ch.isspace() for ch in value):
        return []
    return [(f"{kind}:{record_id}", "address", f"address:{value}")]


async def _deal_links(db: Any, deals: list[str], per: int) -> tuple[list[tuple[str, str, str]],
                                                                      list[str]]:
    """The contacts, the source lead and the company of each deal, with the
    address of each contact and lead. Also the companies, for their domain."""
    out: list[tuple[str, str, str]] = []
    params = {"ids": deals, "per": per}
    for sql, edge, kind in ((_DEAL_CONTACTS_SQL, "contact_of", "contact"),
                            (_DEAL_LEADS_SQL, "lead_of", "lead")):
        for row in (await db.execute(text(sql), params)).fetchall():
            out.append((f"deal:{row.deal_id}", edge, f"{kind}:{row.id}"))
            out += _address_link(kind, row.id, row.email)
    companies: list[str] = []
    for row in (await db.execute(text(_DEAL_COMPANY_SQL), params)).fetchall():
        out.append((f"deal:{row.deal_id}", "company_of", f"company:{row.company_id}"))
        companies.append(str(row.company_id))
    return out, companies


async def _domain_links(db: Any, user: UserContext,
                        companies: list[str]) -> list[tuple[str, str, str]]:
    """The web domain of each company, by the one rule of KG-5
    (``kb_entities.graph.ONE_COMPANY_HOSTS_SQL``): never a free-mail host, a
    site host, or a host that two companies share. The org comes from the
    session's member, beside row level security."""
    from gateway.kb_entities.graph import ONE_COMPANY_HOSTS_SQL

    # ⚠️ Name each column: `Row.t` is a method of SQLAlchemy's row.
    rows = (await db.execute(text(
        f"SELECT o.t AS company_id, o.k AS host FROM ({ONE_COMPANY_HOSTS_SQL}) AS o "
        "WHERE o.t = ANY(CAST(:ids AS text[])) ORDER BY o.t"),
        {"org": str(user.organization_id), "ids": companies},
    )).fetchall()
    return [(f"company:{row.company_id}", "domain", f"domain:{row.host}") for row in rows]


async def related_links(
    user: UserContext, ids: dict[str, list[str]], per: int,
) -> list[tuple[str, str, str]]:
    """The links of the CRM records of *ids* (``kind -> ids``), for the
    company search (FIND-3).

    A deal gives its contacts (``contact_of``), its source lead
    (``lead_of``) and its company (``company_of``). A company gives its deals
    (``deal_of``). Each gives at most *per* records of one edge. A lead and a
    contact give their address, and a company its web domain, as a key for
    the mail of the email app. Ids and addresses only.
    """
    out: list[tuple[str, str, str]] = []
    companies = list(ids.get("company", []))
    async with _tenant_session() as db:
        if ids.get("deal"):
            links, linked = await _deal_links(db, ids["deal"], per)
            out += links
            companies += [c for c in linked if c not in companies]
        for kind, sql in _ADDRESS_SQL.items():
            if ids.get(kind):
                for row in (await db.execute(text(sql), {"ids": ids[kind]})).fetchall():
                    out += _address_link(kind, row.id, row.email)
        if ids.get("company"):
            rows = (await db.execute(text(_COMPANY_DEALS_SQL),
                                     {"ids": ids["company"], "per": per})).fetchall()
            out += [(f"company:{r.company_id}", "deal_of", f"deal:{r.id}") for r in rows]
        if companies:
            out += await _domain_links(db, user, companies)
    return out


async def open_records(
    user: UserContext, ids: dict[str, list[str]],
) -> list[tuple[str, dict[str, Any]]]:
    """The CRM records of *ids* (``kind -> ids``), as ``(kind, row)``, for the
    company search (FIND-3, ``knowledge_graph.md`` §6).

    Each kind is read by its list contract, as :func:`search_records` reads
    it, with the ids as the one filter. A converted lead opens, as
    ``GET /crm/leads/{id}`` opens it. A record of another tenant matches no
    row under row level security, so it gives nothing.
    """
    found: list[tuple[str, dict[str, Any]]] = []
    async with _tenant_session() as db:
        for entity, kind in SEARCH_KINDS:
            mine = ids.get(kind) or []
            if not mine:
                continue
            query = list_contract(
                entity, sort="last_activity_at", direction="desc", page=1,
                page_size=min(len(mine), MAX_PAGE_SIZE),
                extra_where=("id = ANY(CAST(:open_ids AS uuid[]))",),
                extra_params={"open_ids": mine},
            )
            answer = await run_list(db, entity, query, rows_only=True)
            found += [(kind, row) for row in answer.rows]
    return found


def _activity_instant(row: dict[str, Any]) -> datetime:
    """The row's ``last_activity_at`` as an instant, or the earliest one."""
    value = row.get("last_activity_at")
    if not value:
        return _NO_ACTIVITY
    try:
        instant = datetime.fromisoformat(str(value))
    except ValueError:
        return _NO_ACTIVITY
    return instant if instant.tzinfo else instant.replace(tzinfo=UTC)


#: The sort key of a record with no activity: before every real instant.
_NO_ACTIVITY = datetime.min.replace(tzinfo=UTC)


# ── Leads ───────────────────────────────────────────────────────────────────

@router.get("/leads", response_model=ListResponse)
async def list_leads(
    params: ListParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> ListResponse:
    """Leads, newest first. Converted leads are hidden unless asked for."""
    return await _list(LEADS, params, user)


@router.post("/leads", status_code=201)
async def create_lead(
    payload: LeadIn, user: UserContext = Depends(get_current_user),
) -> dict:
    return await create_record(LEADS, payload, user)


@router.get("/leads/{record_id}")
async def get_lead(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    return await _get(LEADS, record_id)


@router.patch("/leads/{record_id}")
async def patch_lead(
    record_id: str, payload: LeadIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    return await patch_record(LEADS, record_id, payload, user)


@router.delete("/leads/{record_id}", response_model=DeleteResponse)
async def delete_lead(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> DeleteResponse:
    return await delete_record(LEADS, record_id, user)


# ── Deals ───────────────────────────────────────────────────────────────────

@router.get("/deals", response_model=ListResponse)
async def list_deals(
    params: ListParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> ListResponse:
    return await _list(DEALS, params, user)


@router.post("/deals", status_code=201)
async def create_deal(
    payload: DealIn, user: UserContext = Depends(get_current_user),
) -> dict:
    return await create_record(DEALS, payload, user)


@router.get("/deals/{record_id}")
async def get_deal(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    return await _get(DEALS, record_id)


@router.patch("/deals/{record_id}")
async def patch_deal(
    record_id: str, payload: DealIn,
    user: UserContext = Depends(get_current_user),
    if_match: str | None = Header(None, alias="If-Match"),
) -> dict:
    """HRD-10c: the one CRM record route that reads ``If-Match``. With no
    header it is the PATCH of before. The chat's ``crm_update_record`` sends
    it for a deal behind ``CHAT_CARD_PRECONDITION_ORGS``."""
    return await patch_record(DEALS, record_id, payload, user, if_match=if_match)


@router.delete("/deals/{record_id}", response_model=DeleteResponse)
async def delete_deal(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> DeleteResponse:
    return await delete_record(DEALS, record_id, user)


# ── Contacts ────────────────────────────────────────────────────────────────

@router.get("/contacts", response_model=ListResponse)
async def list_contacts(
    params: ListParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> ListResponse:
    return await _list(CONTACTS, params, user)


@router.post("/contacts", status_code=201)
async def create_contact(
    payload: ContactIn, user: UserContext = Depends(get_current_user),
) -> dict:
    return await create_record(CONTACTS, payload, user)


@router.get("/contacts/{record_id}")
async def get_contact(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    return await _get(CONTACTS, record_id)


@router.patch("/contacts/{record_id}")
async def patch_contact(
    record_id: str, payload: ContactIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    return await patch_record(CONTACTS, record_id, payload, user)


@router.delete("/contacts/{record_id}", response_model=DeleteResponse)
async def delete_contact(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> DeleteResponse:
    return await delete_record(CONTACTS, record_id, user)


# ── Organizations ───────────────────────────────────────────────────────────

@router.get("/organizations", response_model=ListResponse)
async def list_organizations(
    params: ListParams = Depends(),
    user: UserContext = Depends(get_current_user),
) -> ListResponse:
    return await _list(ORGANIZATIONS, params, user)


@router.post("/organizations", status_code=201)
async def create_organization(
    payload: OrganizationIn, user: UserContext = Depends(get_current_user),
) -> dict:
    return await create_record(ORGANIZATIONS, payload, user)


@router.get("/organizations/{record_id}")
async def get_organization(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> dict:
    return await _get(ORGANIZATIONS, record_id)


@router.patch("/organizations/{record_id}")
async def patch_organization(
    record_id: str, payload: OrganizationIn,
    user: UserContext = Depends(get_current_user),
) -> dict:
    return await patch_record(ORGANIZATIONS, record_id, payload, user)


@router.delete("/organizations/{record_id}", response_model=DeleteResponse)
async def delete_organization(
    record_id: str, user: UserContext = Depends(get_current_user),
) -> DeleteResponse:
    return await delete_record(ORGANIZATIONS, record_id, user)
