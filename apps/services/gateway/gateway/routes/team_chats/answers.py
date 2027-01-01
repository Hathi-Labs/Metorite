"""What Mira answers in one linked WhatsApp group: the routes of an admin
(FO-71b part 5, task 6753).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b.

* ``GET  /team-chats/{chat_id}/answers``: the settings, the teams of the
  company, and what the chosen team can open. ``?team=`` asks for another team.
* ``POST /team-chats/{chat_id}/answers``: save the whole page.
* ``POST /team-chats/{chat_id}/answers/pause``: pause the answers of this group,
  or of every group of the company, or end that pause. It keeps the settings.

Rules that must stay true:

* **The flags come first, then the right**, as in ``people.py``.
* **No notice, no answer** (TR7). A save that turns the answers on needs the
  confirmed notice. A save of other settings never turns them on.
* **The default shares no record.** An empty ``share`` saves an empty scope, and
  Mira then answers only from what the group said.
* **Off ends it.** Off removes the policy, and so does an unlink. So a later
  turn-on starts with an empty share and a new notice, and the policy of a
  silent group never locks its team (``_assert_group_channel_gate``).
* **Off always works.** It needs no team and no fresh page. Every other save
  does: ``seen`` is the time of the settings that the admin looked at. Another
  time answers 409 ``changed``, so an old page never opens again what another
  admin closed.
* The page offers :data:`DETAILS` only, and a save writes only what the page
  shows. ``tasks`` says if a person may ask Mira for a task. The task waits on
  a card for that person (FO-76). It is null while decisions are off, and a save
  with null keeps what is there. A turn-on starts with none.
* No refusal holds a slug, an id or a flag. ``policy.PolicyError`` holds them,
  so :func:`_policy_refusal` gives its own words.
* ``policy.py`` is the one writer, and ``answer_settings`` says what "on" is.

Fence: ``tests/unit/test_team_chats_reply_settings_r8.py``.
"""

from __future__ import annotations

from typing import Any, Literal

from acb_auth import UserContext, get_current_user, require_feature_router
from acb_common.db import current_tenant
from fastapi import APIRouter, Depends, HTTPException, Request
from gateway.db import tenant_session
from gateway.routes.admin._common import record_admin_change
from gateway.routes.projects.decisions import decisions_allowed
from gateway.routes.team_chats.core import (
    FEATURE,
    MANAGE,
    answered,
    refuse,
    require_team_chats,
    write_session,
)
from gateway.routes.team_chats.people import require_reply
from gateway.routes.team_chats.upload import read_json
from gateway.routes.team_chats.whatsapp import NoStoreRoute, require_connect
from gateway.team_channels import answer_settings, policy, store, wa_link
from gateway.team_channels.group_read import GROUP_PREFIX, bound_group_read, group_slug
from gateway.team_channels.store import _BOUND_ORG
from pydantic import BaseModel, ConfigDict, StrictBool, StrictStr, ValidationError
from sqlalchemy import text

MAX_BODY_BYTES = 64 * 1024

router = APIRouter(
    prefix="/team-chats/{chat_id}/answers", tags=["team-chats"], route_class=NoStoreRoute,
    dependencies=[Depends(require_team_chats), require_feature_router(FEATURE),
                  Depends(require_connect), Depends(require_reply), MANAGE],
)

#: The details of each record kind that the page offers, with their words. Each
#: key is a core field of its kind (``policy.crm_core_fields``). A currency goes
#: with its amount.
DETAILS: dict[str, tuple[tuple[str, str], ...]] = {
    "leads": (("email", "Email"), ("phone", "Phone"), ("mobile", "Mobile"),
              ("industry", "Industry"), ("lead_source", "Where it came from"),
              ("owner_email", "Owner"), ("description", "Description")),
    "deals": (("amount", "Amount"), ("probability", "Chance to win"),
              ("expected_close_date", "Expected close date"), ("next_step", "Next step"),
              ("owner_email", "Owner"), ("description", "Description")),
    "contacts": (("title", "Job title"), ("email", "Email"), ("phone", "Phone"),
                 ("mobile", "Mobile"), ("owner_email", "Owner"),
                 ("description", "Description")),
    "organizations": (("industry", "Industry"), ("website", "Website"), ("phone", "Phone"),
                      ("email", "Email"), ("owner_email", "Owner"),
                      ("description", "Description")),
}
_WITH = {"amount": "currency"}

_TEAMS_SQL = f"""
SELECT slug, COALESCE(NULLIF(display_name, ''), slug) AS name
  FROM org_group
 WHERE organization_id = {_BOUND_ORG}
 ORDER BY lower(display_name), slug
"""


def _not_linked() -> HTTPException:
    """One answer for each group that is no linked group of the company."""
    return refuse(404, "not_linked", "This group is not linked to WhatsApp now.")


def _no_team() -> HTTPException:
    return refuse(422, "no_team", "Choose a team of your company.")


def _policy_refusal(exc: policy.PolicyError) -> HTTPException:
    if exc.code in ("bad_group", "unknown_group"):
        return _no_team()
    if exc.code == "group_cannot_read":
        return refuse(422, "team_cannot_open",
                      "This team cannot open all that you chose. Look at the list again.")
    return refuse(422, "bad_request", "The request holds a value that is not good.")


# ── What the page shows ─────────────────────────────────────────────────────

def _share(scope: dict[str, Any], projects: set[str], records: bool) -> dict[str, Any]:
    """The stored scope as the page shows it: only what the team can open."""
    fields = scope.get("fields") or {}
    kinds = scope.get("crm_kinds") or [] if records else []
    return {
        "projects": [p for p in scope.get("projects") or [] if p in projects],
        "records": {k: [n for n, _ in DETAILS[k] if n in (fields.get(k) or [])] for k in kinds},
    }


async def _page(db: Any, chat_id: str, team: str | None) -> dict[str, Any]:
    on = await answer_settings.linked_answers(db, chat_id)
    if on is None:
        raise _not_linked()
    held = await policy.read_policy(db, chat_id)
    seen = held.updated_at.isoformat() if held else None
    # A policy of another writer that no admin turned on here says nothing yet.
    live = held if on else None
    teams = [dict(r._mapping) for r in (await db.execute(text(_TEAMS_SQL))).all()]
    saved = group_slug(live.group_subject) if live else None
    chosen = team or saved
    read = await bound_group_read(db, GROUP_PREFIX + chosen) if chosen else None
    if team and read is None:
        raise _no_team()
    projects = await policy.group_project_names(db, read.visibility) if read else []
    records = bool(read and read.crm)
    here, everywhere = await answer_settings.pauses(db, chat_id)
    return {
        "on": on,
        "seen": seen,
        "paused": {"group": here, "company": everywhere},
        "team": saved,
        "tasks": (bool(live) and policy.CREATE_TASK in live.actions
                  if decisions_allowed(current_tenant()) else None),
        "share": _share(live.scope if live else {}, {p["id"] for p in projects}, records),
        "teams": teams,
        "choices": {"team": chosen if read else None, "projects": projects, "records": records},
        "details": {k: [{"key": n, "label": label} for n, label in v]
                    for k, v in DETAILS.items()},
    }


async def _read(chat_id: str, team: str | None) -> dict[str, Any]:
    if "\x00" in (team or ""):
        raise _no_team()  # Postgres refuses it in a text
    async with tenant_session() as db:
        return await _page(db, chat_id, (team or "").strip().lower() or None)


@router.get("", summary="What Mira answers in one linked group")
async def read_answers(chat_id: str, team: str | None = None) -> dict[str, Any]:
    return await answered(_read(chat_id, team))


# ── The save ────────────────────────────────────────────────────────────────

class _Share(BaseModel):
    model_config = ConfigDict(extra="forbid")

    projects: list[StrictStr] = []
    records: dict[StrictStr, list[StrictStr]] = {}


class _Save(BaseModel):
    """The whole page. *seen* is null when the page saw no settings yet. A save
    with *on* false reads no other value."""

    model_config = ConfigDict(extra="forbid")

    on: StrictBool
    team: StrictStr = ""
    share: _Share = _Share()
    #: If a person may ask Mira for a task. None keeps what is there.
    tasks: StrictBool | None = None
    seen: StrictStr | None = None
    notice_confirmed: StrictBool = False


def _scope(share: _Share, tasks: bool) -> dict[str, Any]:
    """The scope of the policy for *share*. Nothing chosen is the empty scope. The
    act of a task needs its app, and an app with no project reads nothing."""
    scope: dict[str, Any] = {}
    apps = [a for a, wanted in (("projects", share.projects or tasks), ("crm", share.records)) if wanted]
    if apps:
        scope["apps"] = apps
    if share.projects:
        scope["projects"] = share.projects
    if share.records:
        fields: dict[str, list[str]] = {}
        for kind, names in share.records.items():
            offered = {n for n, _ in DETAILS.get(kind, ())}
            if not set(names) <= offered:
                raise policy.PolicyError("bad_scope", "a detail that the page does not offer")
            fields[kind] = [f for n in names for f in (n, _WITH.get(n)) if f]
        scope["crm_kinds"] = list(share.records)
        scope["fields"] = fields
    return policy.check_scope(scope)


async def _turn_on(db: Any, chat_id: str, asked: _Save, by: str, was_on: bool) -> None:
    """Save the settings of a group whose answers are on after this save."""
    held = await policy.read_policy(db, chat_id)
    if asked.seen != (held.updated_at.isoformat() if held else None):
        raise refuse(409, "changed", "Another admin changed this. Look at it again.")
    if not was_on and asked.notice_confirmed is not True:
        raise refuse(422, "no_notice", "Post the notice in the group, and tick the box.")
    kept = bool(held and was_on and policy.CREATE_TASK in held.actions)
    # The page hides the choice while the org has no cards, so no save can start it.
    tasks = kept if asked.tasks is None else (
        asked.tasks and (kept or decisions_allowed(current_tenant())))
    await policy.save_policy(
        db, chat_id, group_subject=policy.check_group_subject(GROUP_PREFIX + asked.team.strip()),
        scope=_scope(asked.share, tasks), actions=[policy.CREATE_TASK] if tasks else [],
        updated_by=by)
    if not was_on:
        await policy.set_answers_on(db, chat_id)


async def _write(db: Any, chat_id: str, asked: _Save, by: str) -> tuple[bool, dict[str, Any]]:
    """Save in the caller's transaction. Gives if this save turned the answers
    on or off, and the page as it is now."""
    if await answer_settings.linked_answers(db, chat_id) is None:
        raise _not_linked()
    # The group first, as each writer takes it. Two saves then take turns.
    await store.lock_channel(db, chat_id.strip().lower())
    was_on = await answer_settings.answers_on(db, chat_id)
    if asked.on:
        await _turn_on(db, chat_id, asked, by, was_on)
    else:
        await policy.delete_policy(db, chat_id)
    page = await _page(db, chat_id, None)
    if asked.on and not (set(asked.share.projects) <= set(page["share"]["projects"])
                         and set(asked.share.records) <= set(page["share"]["records"])):
        # An old page offered it, and it is archived now. Nothing hidden is saved.
        raise refuse(422, "team_cannot_open",
                     "This team cannot open all that you chose. Look at the list again.")
    if page["on"] is not asked.on:  # verify, do not predict
        raise refuse(503, "store_failed", "This did not work. Try again in a minute.")
    return asked.on != was_on, page


async def _save(request: Request, user: UserContext, chat_id: str) -> dict[str, Any]:
    try:
        asked = _Save.model_validate(await read_json(request, MAX_BODY_BYTES))
    except ValidationError:
        raise refuse(422, "bad_request", "The request holds a value that is not good.") from None
    refused: HTTPException | None = None
    try:
        async with write_session(turn=False) as db:
            turned, page = await _write(db, chat_id, asked, user.email or "")
    except policy.PolicyError as exc:
        refused = _policy_refusal(exc)
    if refused is not None:
        raise refused
    record_admin_change(
        user.email, "org.team_chat_answers_set", f"team_chat:{chat_id.strip().lower()}",
        on=page["on"], turned=turned, team=page["team"], share=page["share"],
        tasks=page["tasks"])
    return page


@router.post("", summary="Save what Mira answers in one linked group")
async def save_answers(
    chat_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await answered(_save(request, user, chat_id))


# ── The two pauses ──────────────────────────────────────────────────────────

class _Pause(BaseModel):
    model_config = ConfigDict(extra="forbid")

    where: Literal["group", "company"]
    paused: StrictBool


async def _pause(request: Request, user: UserContext, chat_id: str) -> dict[str, Any]:
    try:
        asked = _Pause.model_validate(await read_json(request, MAX_BODY_BYTES))
    except ValidationError:
        raise refuse(422, "bad_request", "The request holds a value that is not good.") from None
    cid = chat_id.strip().lower()
    async with write_session(turn=False) as db:
        if await answer_settings.linked_answers(db, cid) is None:
            raise _not_linked()
        if asked.where == "group":
            changed = await store.set_answers_paused(db, cid, paused=asked.paused)
        else:
            changed = await wa_link.set_answers_paused(db, paused=asked.paused)
        page = await _page(db, cid, None)
        if page["paused"][asked.where] is not asked.paused:  # verify, do not predict
            raise refuse(503, "store_failed", "This did not work. Try again in a minute.")
    if changed:
        record_admin_change(
            user.email, "org.team_chat_answers_paused",
            f"team_chat:{cid}" if asked.where == "group" else "team_chat_wa:answers",
            paused=asked.paused)
    return page


@router.post("/pause", summary="Pause what Mira answers, in one group or in all")
async def pause_answers(
    chat_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await answered(_pause(request, user, chat_id))
