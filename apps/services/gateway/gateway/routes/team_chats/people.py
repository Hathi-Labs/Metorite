"""The people of the linked WhatsApp groups: the routes of an admin (FO-77,
task 5110, FO-71b part 2).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3, FO-71b.

* ``GET  /team-chats/people``: each linked group, with its people.
* ``POST /team-chats/people/refresh``: ask WhatsApp again for one group.
* ``POST /team-chats/people/match``: match a person to a member.
* ``POST /team-chats/people/unmatch``: take that match away.
* ``POST /team-chats/people/guest``: approve a guest of one group, or end it.

Rules that must stay true:

* **The flags come first, then the right**, as in ``whatsapp.py``. The last
  flag is ``TEAM_CHATS_REPLY_ORGS``, and each route answers 404 without it.
* An admin sees the name and the phone of each person here, also when the
  admin does not read the group. No message shows.
* An id that is not of a linked group of the org gives one 404.
* An audit row names the row of the person and the member, by id only.

Fence: ``tests/unit/test_team_channel_unmatched_r8.py``.
"""

from __future__ import annotations

from collections.abc import Awaitable
from typing import Any

from acb_auth import UserContext, get_current_user, require_feature_router
from fastapi import APIRouter, Depends, HTTPException, Request
from gateway.db import tenant_session
from gateway.routes.admin._common import record_admin_change
from gateway.routes.team_chats.core import (
    FEATURE,
    MANAGE,
    answered,
    no_chat,
    refuse,
    require_team_chats,
    write_session,
)
from gateway.routes.team_chats.people_refresh import refresh
from gateway.routes.team_chats.upload import read_json
from gateway.routes.team_chats.whatsapp import NoStoreRoute, require_connect
from gateway.team_channels import chat_admin, people
from gateway.team_channels.flags import team_chats_reply_allowed
from pydantic import BaseModel, ConfigDict, StrictBool, StrictStr, ValidationError

MAX_BODY_BYTES = 4 * 1024


async def require_reply(user: UserContext = Depends(get_current_user)) -> None:
    """404 unless ``TEAM_CHATS_REPLY_ORGS`` holds the org of the session."""
    if not team_chats_reply_allowed(user.organization_id):
        raise refuse(404, "not_found", "There is nothing here.")


router = APIRouter(
    prefix="/team-chats/people", tags=["team-chats"], route_class=NoStoreRoute,
    dependencies=[Depends(require_team_chats), require_feature_router(FEATURE),
                  Depends(require_connect), Depends(require_reply), MANAGE],
)

_REFUSALS: dict[str, tuple[int, str]] = {
    "no_person": (404, "This person is not in a linked group now."),
    "verified": (409, "A member verified this phone, so you cannot match it to someone else. "
                      "Refresh your other groups first. If that member has left, approve the "
                      "person as a guest."),
    "no_id": (409, "WhatsApp does not show who this person is, so you cannot match them. "
                   "If they are a member, ask them to link their WhatsApp first. "
                   "Else approve them as a guest."),
    "is_member": (409, "This person is a member of your company, not a guest."),
    "not_active": (422, "Choose an active member of your company."),
    "not_member": (403, "Only an active member can do this."),
}


async def _work[T](work: Awaitable[T]) -> T:
    """:func:`core.answered`, with the refusals of ``people`` first."""

    async def first() -> T:
        failed: HTTPException
        try:
            return await work
        except people.PeopleError as exc:
            status, message = _REFUSALS[exc.code]
            failed = refuse(status, exc.code, message)
        raise failed

    return await answered(first())


async def _asked[M: BaseModel](request: Request, model: type[M]) -> M:
    try:
        return model.model_validate(await read_json(request, MAX_BODY_BYTES))
    except ValidationError:
        raise refuse(422, "bad_request", "The request holds a value that is not good.") from None


async def _groups() -> dict[str, Any]:
    async with tenant_session() as db:
        found = await people.groups(db)
        names = await chat_admin.names_of(db, {p.member for g in found for p in g.people
                                               if p.member})
    return {"groups": [{
        "chat_id": g.chat_id, "title": g.title, "known": g.known, "asked_at": g.asked_at,
        # The people who stop the answers of Mira in this group.
        "unmatched": sum(1 for p in g.people if not p.member and not p.guest),
        "people": [{"id": p.id, "name": p.label, "phone": p.phone, "member": p.member,
                    "member_name": names.get(p.member or ""),
                    "how": p.how, "guest": p.guest} for p in g.people],
    } for g in found]}


@router.get("", summary="The people of the linked WhatsApp groups")
async def read_people() -> dict[str, Any]:
    return await _work(_groups())


class _Refresh(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chat_id: StrictStr


async def _refresh(request: Request) -> dict[str, Any]:
    asked = await _asked(request, _Refresh)
    if await refresh(asked.chat_id) is None:
        raise no_chat()
    return await _groups()


@router.post("/refresh", summary="Ask WhatsApp again who is in one group")
async def refresh_people(request: Request) -> dict[str, Any]:
    return await _work(_refresh(request))


class _Match(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person_id: StrictStr
    member: StrictStr


async def _match(request: Request, user: UserContext) -> dict[str, Any]:
    asked = await _asked(request, _Match)
    async with write_session(turn=False) as db:
        uid = await people.match(db, user.email or "", asked.person_id, asked.member)
    record_admin_change(user.email, "org.team_chat_person_matched",
                        f"team_chat_person:{asked.person_id}", member_id=uid)
    return await _groups()


@router.post("/match", summary="Match a person of a group to a member")
async def match_person(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _work(_match(request, user))


class _Unmatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person_id: StrictStr


async def _unmatch(request: Request, user: UserContext) -> dict[str, Any]:
    asked = await _asked(request, _Unmatch)
    async with write_session(turn=False) as db:
        done = await people.unmatch(db, asked.person_id)
    if done:
        record_admin_change(user.email, "org.team_chat_person_unmatched",
                            f"team_chat_person:{asked.person_id}")
    return await _groups()


@router.post("/unmatch", summary="Take the match of a person away")
async def unmatch_person(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _work(_unmatch(request, user))


class _Guest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    person_id: StrictStr
    guest: StrictBool


async def _guest(request: Request, user: UserContext) -> dict[str, Any]:
    asked = await _asked(request, _Guest)
    async with write_session(turn=False) as db:
        done = await people.set_guest(db, user.email or "", asked.person_id, guest=asked.guest)
    if done:
        record_admin_change(user.email, "org.team_chat_guest", f"team_chat_person:{asked.person_id}",
                            guest=asked.guest)
    return await _groups()


@router.post("/guest", summary="Approve a guest of one group, or end that")
async def guest_person(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _work(_guest(request, user))
