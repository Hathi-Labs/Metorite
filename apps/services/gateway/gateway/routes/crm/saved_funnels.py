"""CRM · saved funnels — the rules of a saved view of ``funnel`` (CRX rung 5e).

Spec: ``project-docs/specs/crm_complete.md`` §7a, "5e". The routes are the ones
of a saved view (``views.py``), so a saved funnel has its owner rule, its share
rule and its Change history. This module holds what is special to a funnel. It
has no route.

* **A saved funnel holds the choices of the Funnel screen, and no number.**
  :func:`check_choices` admits those choices only. The range is a word
  ("the last 90 days"), so it moves with the day.
* **A part that is gone is said in words** (:func:`problems`): the pipeline, the
  owner or the source group. A funnel never opens empty with no reason.
* **A pin is of one member.** ``crm_views.pinned_by`` holds the address of each
  member who pinned the funnel. The wire says ``pinned`` for the caller only. A
  purge of a member takes the address off (:func:`scrub_member`).

Dark behind ``CRM_SAVED_FUNNELS_ORGS``, which needs ``CRM_FUNNEL_ORGS``
(``flags.saved_funnels_allowed``). Fence: ``test_crm_saved_funnels_r8.py`` (R8).
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import HTTPException
from gateway.crm_sync import value_groups as vg
from gateway.routes.crm import value_groups
from gateway.routes.crm.core import current_tenant, refuse_in_mirror_mode
from gateway.routes.crm.flags import saved_funnels_allowed
from gateway.routes.crm.funnel import pipeline_refusal
from gateway.routes.crm.records import ACTIVE_MEMBER_RULE, refuse_nul
from pydantic import BaseModel
from sqlalchemy import text

#: The entity of a saved view that holds a funnel.
FUNNEL = "funnel"
#: The most funnels that one member pins to the CRM Home (the owner's default).
MAX_PINS = 4
#: The ranges of the Funnel screen (``RANGE_OPTIONS`` in ``lib/funnel.ts``).
RANGES = ("all", "30", "90", "365")
#: The longest text of one choice. A source token is never longer.
MAX_TEXT = vg.TOKEN_MAX

#: The choices of a funnel and the value of each one that is not set.
_DEFAULTS: dict[str, Any] = {
    "pipeline": "", "chain": False, "range": "90", "source": "", "owner": "",
    "recorded_only": False, "basis": "previous",
}
_WORDS: dict[str, tuple[str, ...]] = {"range": RANGES, "basis": ("previous", "start")}


class FunnelProblem(BaseModel):
    """One part of a saved funnel that is gone, in words."""

    #: ``pipeline``, ``owner`` or ``source``.
    part: Literal["pipeline", "owner", "source"]
    message: str


def allowed() -> bool:
    """True when the bound organization has saved funnels."""
    return saved_funnels_allowed(current_tenant())


async def refuse_in_mirror(db: Any) -> None:
    """409 in Mirror mode, as the funnel itself."""
    await refuse_in_mirror_mode(
        db, "mirror_mode_funnel",
        "A saved funnel reads the stage moves that this CRM logs. Another system "
        "owns the stages here, so there is no move to read.",
    )


def _refuse(message: str) -> HTTPException:
    return HTTPException(status_code=422, detail=message)


def check_choices(filters: dict[str, Any]) -> dict[str, Any]:
    """The choices of a funnel, each one set. A key that is no choice is a 422,
    so a saved funnel never holds a number."""
    unknown = sorted(set(filters) - set(_DEFAULTS))
    if unknown:
        raise _refuse(f"Unknown choice {unknown}. One of: {sorted(_DEFAULTS)}.")
    out: dict[str, Any] = {}
    for key, default in _DEFAULTS.items():
        value = filters.get(key)
        value = default if value is None else value
        if isinstance(default, bool):
            if not isinstance(value, bool):
                raise _refuse(f"'{key}' must be true or false.")
        elif not isinstance(value, str) or len(value.strip()) > MAX_TEXT:
            raise _refuse(f"'{key}' must be text of at most {MAX_TEXT} characters.")
        else:
            value = value.strip()
        if key in _WORDS and value not in _WORDS[key]:
            raise _refuse(f"'{key}' must be one of {', '.join(_WORDS[key])}.")
        out[key] = value
    refuse_nul([(k, out[k]) for k in ("pipeline", "source", "owner")])
    if not out["pipeline"]:
        raise _refuse("A saved funnel needs a pipeline.")
    return out


def check_shape(
    layout: str | None, sort: Any, columns: Any, pipeline_id: str | None,
) -> None:
    """A funnel has no board, no sort, no columns and no pipeline of a list."""
    if layout not in (None, "list") or sort is not None or columns is not None or pipeline_id:
        raise _refuse("A saved funnel holds its choices in 'filters' only.")


async def check_save(db: Any, choices: dict[str, Any]) -> dict[str, Any]:
    """The choices to store. A pipeline that is gone is a 422. The source is
    pinned to the id of its value group, so a rename changes no saved funnel."""
    refusal = await pipeline_refusal(db, choices["pipeline"], choices["chain"])
    if refusal is not None:
        raise _refuse(refusal)
    source = await value_groups.pin_word(db, "leads", "lead_source", choices["source"])
    return {**choices, "source": source}


async def problems(db: Any, rows: list[Any]) -> dict[str, list[FunnelProblem]]:
    """Each saved funnel of *rows*, by id, with each of its parts that is gone.

    One question for each different pipeline, and never one for each funnel."""
    if not rows:
        return {}
    members = {str(r.email).lower() for r in (await db.execute(
        text("SELECT email FROM app_user WHERE organization_id = CAST(:org AS uuid) "
             f"AND {ACTIVE_MEMBER_RULE}"),
        {"org": current_tenant()},
    )).fetchall()}
    field = value_groups.field_of("leads", "lead_source")
    groups = ({g.id for g in vg.approved(await value_groups.read_groups(db, field))}
              if field is not None else set())
    out: dict[str, list[FunnelProblem]] = {}
    refusals: dict[tuple[str, bool], str | None] = {}
    for row in rows:
        choices = {**_DEFAULTS, **(row.filters or {})}
        found: list[FunnelProblem] = []
        asked = (str(choices["pipeline"]), bool(choices["chain"]))
        if asked not in refusals:
            refusals[asked] = await pipeline_refusal(db, *asked)
        refusal = refusals[asked]
        if refusal is not None:
            found.append(FunnelProblem(part="pipeline", message=refusal))
        owner = str(choices["owner"])
        if owner and owner.lower() != "me" and owner.lower() not in members:
            found.append(FunnelProblem(part="owner", message=(
                f"{owner} is not an active member now. The funnel counts only the "
                "records that still have this owner.")))
        token = vg.GROUP_TOKEN.fullmatch(str(choices["source"]))
        if token is not None and token[1] not in groups:
            found.append(FunnelProblem(part="source", message=(
                f"The source group “{vg.shown(token[2])}” is gone. Pick another source.")))
        out[str(row.id)] = found
    return out


def pinned_for(row: Any, me: str) -> bool | None:
    """True when *me* pinned this funnel. None for a view that is no funnel."""
    if row.entity != FUNNEL:
        return None
    return me in (getattr(row, "pinned_by", None) or [])


#: One pin of a member at a time, so two clicks never pass the limit.
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"
_COUNT_SQL = (
    "SELECT count(*) FROM crm_views WHERE organization_id = CAST(:org AS uuid) "
    "AND entity = 'funnel' AND CAST(:me AS text) = ANY(pinned_by) "
    "AND (shared OR lower(owner_email) = :me) AND id <> CAST(:id AS uuid)"
)
_PIN_SQL = (
    "UPDATE crm_views SET pinned_by = CASE WHEN :pinned "
    "THEN array_append(array_remove(pinned_by, CAST(:me AS text)), CAST(:me AS text)) "
    "ELSE array_remove(pinned_by, CAST(:me AS text)) END "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"
)


async def set_pin(db: Any, row: Any, me: str, *, pinned: bool) -> None:
    """Pin the funnel *row* to the CRM Home of *me*, or take the pin off. A pin
    past :data:`MAX_PINS` is a 409. Only a funnel that *me* can see counts."""
    if row.entity != FUNNEL:
        raise _refuse("Only a saved funnel goes on the CRM Home.")
    bound = {"org": current_tenant(), "id": str(row.id), "me": me}
    if pinned:
        await db.execute(text(_LOCK_SQL), {"key": f"crm_funnel_pin:{bound['org']}:{me}"})
        if int((await db.execute(text(_COUNT_SQL), bound)).scalar() or 0) >= MAX_PINS:
            raise HTTPException(status_code=409, detail=(
                f"Your CRM Home holds {MAX_PINS} funnels. Unpin one first."))
    await db.execute(text(_PIN_SQL), {**bound, "pinned": pinned})


async def scrub_member(db: Any, org_id: str, email: str) -> None:
    """Take the address of a purged member off each pin, in the caller's
    transaction (``admin/members.purge_crm_member``)."""
    await db.execute(
        text("UPDATE crm_views SET pinned_by = array_remove(pinned_by, CAST(:me AS text)) "
             "WHERE organization_id = CAST(:org AS uuid) AND CAST(:me AS text) = ANY(pinned_by)"),
        {"org": str(org_id), "me": email.strip().lower()},
    )


__all__ = [
    "FUNNEL", "MAX_PINS", "FunnelProblem", "allowed", "check_choices", "check_save",
    "check_shape", "pinned_for", "problems", "refuse_in_mirror", "scrub_member", "set_pin",
]
