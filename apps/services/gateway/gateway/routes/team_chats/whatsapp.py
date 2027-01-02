"""Connect WhatsApp: the routes of the page (TC-WA-3, task 6218, D272).

Spec: ``project-docs/specs/team_chats.md`` §7.12.6, with §7.12.2 rules 12
to 14.

* ``GET  /team-chats/whatsapp``: the state, the name of the number, the last
  message and the open holes. The QR goes only to the admin who started the
  pairing.
* ``POST /team-chats/whatsapp/connect``: start a pairing, after the admin
  read the words of the risk.
* ``POST /team-chats/whatsapp/cancel``: end the pairing of this admin.
* ``GET  /team-chats/whatsapp/groups``: the groups of the number.
* ``POST /team-chats/whatsapp/link``: link one group, with its readers and a
  confirmed notice.
* ``POST /team-chats/whatsapp/unlink``: end the link of one group.
* ``POST /team-chats/whatsapp/disconnect``: log the device out.
* ``POST /team-chats/whatsapp/team``: turn "Send to the team" on or off for the
  number (WN-10, §7.12.8), after a tick that the admin read the words. It needs
  ``WHATSAPP_TEAM_NUMBER_ORGS`` too (404). It sends no message.

Rules that must stay true:

* **The flags come first, then the right.** ``TEAM_CHATS_ORGS`` (404), the
  chat feature (403), ``TEAM_CHATS_CONNECT_ORGS`` (404) and then
  ``admin:access:manage`` (403). No route declares a body, because FastAPI
  reads a body before any dependency.
* **The org comes from the session** (R5). The control client signs each call
  for the bound org of the session, and never for an org of the request.
* **Each answer holds** ``Cache-Control: no-store``, also a refusal
  (:class:`NoStoreRoute`). An answer can hold a QR code.
* **The QR goes to the starter only.** ``qr`` and ``qr_expires_at`` are in an
  answer only for the member whose pairing runs. Another admin gets
  ``pairing_by_other``.
* **No log line holds a QR code, a title, a name of a number or a JID.** A
  refusal of the service becomes one fixed code (:func:`_control_refusal`).
* **A hole names no group.** The status gives the times of each open hole,
  and no channel id or title.
* The messages stay after an unlink and after Disconnect. Both delete the photos
  and files that the number brought (§7.15.9), also for an org that left
  ``TEAM_CHATS_FILES_ORGS``. ``live_files`` says how many before the act: on each
  group of the list, and for the whole number in the status. With none, the key is
  absent.
* An unlink also ends Mira's answers in the group. ``answers_on`` on a group of the
  list says it, and it is absent while they are off (task 7439).
* **A linked group that the number left stays in the list**, with ``left``, so an
  admin can unlink it (task 7405).

Fence: ``tests/unit/test_wa_connect_routes_r8.py``.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from acb_auth import UserContext, get_current_user, require_feature_router
from acb_common import get_logger
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from gateway.db import current_tenant, tenant_session
from gateway.reach import team_number
from gateway.routes.admin._common import record_admin_change
from gateway.routes.team_chats.core import (
    FEATURE,
    MANAGE,
    ShapedRoute,
    answered,
    chat_row,
    refuse,
    require_team_chats,
    write_session,
)
from gateway.routes.team_chats.people_refresh import refresh as refresh_people
from gateway.routes.team_chats.upload import read_json
from gateway.team_channels import (
    answer_settings,
    chat_admin,
    files,
    policy,
    store,
    wa_control,
    wa_link,
)
from gateway.team_channels import people as team_people
from gateway.team_channels.flags import (
    team_chats_connect_allowed,
    team_chats_files_allowed,
    team_chats_reply_allowed,
    team_number_allowed,
)
from gateway.team_channels.store import TeamChannelError
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr, ValidationError

_log = get_logger("gateway.routes.team_chats.whatsapp")

#: The largest body. 500 readers are about 64 KB.
MAX_BODY_BYTES = 128 * 1024
#: The longest title of a group that the list gives (``store._MAX_TITLE``).
MAX_TITLE = 120
#: The most open holes that the status shows. Each hole of one time is one.
MAX_HOLES = 5
#: The tries of a Disconnect to delete the files of the groups.
FILE_DROP_TRIES = 3

_NO_STORE = {"Cache-Control": "no-store"}


class NoStoreRoute(ShapedRoute):
    """A route whose every answer holds ``Cache-Control: no-store``, also a
    refusal of a dependency. An answer of the status can hold a QR code."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def no_store(request: Request) -> Response:
            refused: HTTPException
            try:
                answer = await handler(request)
            except HTTPException as exc:
                refused = exc
            else:
                answer.headers["Cache-Control"] = "no-store"
                return answer
            return JSONResponse({"detail": refused.detail}, status_code=refused.status_code,
                                headers={**(refused.headers or {}), **_NO_STORE})

        return no_store


async def require_connect(user: UserContext = Depends(get_current_user)) -> None:
    """404 unless ``TEAM_CHATS_CONNECT_ORGS`` (and ``TEAM_CHATS_ORGS``) hold
    the org of the session."""
    if not team_chats_connect_allowed(user.organization_id):
        raise refuse(404, "not_found", "There is nothing here.")


router = APIRouter(
    prefix="/team-chats/whatsapp", tags=["team-chats"], route_class=NoStoreRoute,
    dependencies=[Depends(require_team_chats), require_feature_router(FEATURE),
                  Depends(require_connect), MANAGE],
)


# ── The refusals ────────────────────────────────────────────────────────────

#: The answer of each refusal of the writers (``wa_link``, ``store``).
_REFUSALS: dict[str, tuple[int, str]] = {
    "pairing_by_other": (409, "Another admin connects the number now."),
    "exists": (409, "A number is connected already. Disconnect it first."),
    "no_notice": (422, "Post the notice in the group, and tick the box."),
    "linked": (409, "This group is linked already."),
    "linked_elsewhere": (409, "Another team chat holds this group already."),
    "no_channel": (422, "There is no group from a file with that id."),
    "not_member": (403, "Only an active member can do this."),
    "bad_group": (422, "That is not a WhatsApp group."),
}


def _writer_refusal(exc: TeamChannelError) -> HTTPException | None:
    found = _REFUSALS.get(exc.code)
    if found is None:
        return None
    status, message = found
    return refuse(status, exc.code, message)


def _control_refusal(exc: wa_control.ControlError) -> HTTPException:
    """One fixed answer for a call to the service that gave no good answer.
    The line holds the code only."""
    _log.warning("team_chats.wa_page_control", code=exc.code)
    if exc.code == "try_again":
        return refuse(503, "try_again", "WhatsApp did not start. Try again in a minute.")
    return refuse(503, "wa_unavailable", "We cannot reach WhatsApp now. Try again in a minute.")


async def _work[T](work: Awaitable[T]) -> T:
    """:func:`core.answered`, with the refusals of the writers and of the
    service first. Each raise is outside the ``except``, so the new error
    keeps no link to the old one."""

    async def first() -> T:
        failed: Exception
        try:
            return await work
        except TeamChannelError as exc:
            found = _writer_refusal(exc)
            if found is None:
                raise  # core.answered gives its answer
            failed = found
        except wa_control.ControlError as exc:
            failed = _control_refusal(exc)
        raise failed

    return await answered(first())


# ── The status ──────────────────────────────────────────────────────────────

def _holes(gaps: tuple[wa_link.OpenGap, ...]) -> dict[str, Any]:
    """The open holes, with no channel. One time of all the groups is one."""
    times = sorted({(g.from_at, g.to_at) for g in gaps}, reverse=True)
    return {
        "count": len(times),
        "oldest_from": min((f for f, _ in times), default=None),
        "shown": [{"from": f, "to": t} for f, t in times[:MAX_HOLES]],
    }


def _shown_state(service: str, row: wa_link.DeviceStatus) -> str:
    """The state that the page shows. The service knows the live state. After
    a logout or a ban the service forgets the device, and the row keeps why.
    A pairing row that is still in its grace shows as a pairing, so a second
    admin sees "in progress" and not a Connect that the start refuses."""
    if service == "none" and row.state in ("logged_out", "banned", "pairing"):
        return row.state
    return service


async def _status(user: UserContext) -> dict[str, Any]:
    """The status body of the page, for the caller."""
    live = (await wa_control.status()).body
    service = str(live.get("state") or "none")
    email = user.email or ""
    async with tenant_session() as db:
        if service == "none":
            # The service holds no pairing, so a pairing row past the grace is
            # over, and another admin may start one. A newer row may still wait
            # for the answer of the service to its start.
            await wa_link.end_pairing(db, stale_only=True,
                                      older_than_s=wa_link.PAIRING_GRACE_S)
        row = await wa_link.status(db, email)
        state = _shown_state(service, row)
        # The two states with a Disconnect. The count holds each group, also one that the
        # number left, and it needs no answer of the list of the groups.
        live_files = (sum((await files.live_counts(db)).values())
                      if state in ("connected", "disconnected") else 0)
    mine = state == "pairing" and row.mine
    name = str(live.get("name") or "") if state == "connected" else ""
    body: dict[str, Any] = {
        "state": state,
        "name": name or row.display_name,
        "last_message_at": row.last_message_at,
        "pairing_by_other": state == "pairing" and not mine,
        "holes": _holes(row.open_gaps),
    }
    if live_files:
        body["live_files"] = live_files
    if team_number_allowed(user.organization_id):
        # The key is absent off the flag, so the page then shows no switch.
        body["team"] = (await team_number.read(str(user.organization_id))).team
    if mine and live.get("qr"):
        body["qr"] = live["qr"]
        body["qr_expires_at"] = live.get("qr_expires_at")
    return body


@router.get("", summary="The WhatsApp number of the company")
async def read_whatsapp(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    return await _work(_status(user))


# ── Connect and cancel ──────────────────────────────────────────────────────

class _Connect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    risk_read: StrictBool = False


class _Team(_Connect):
    on: StrictBool


async def _end_mine(user: UserContext) -> None:
    async with write_session(turn=False) as db:
        await wa_link.end_pairing(db, user.email or "")


async def _connect(request: Request, user: UserContext) -> dict[str, Any]:
    try:
        asked = _Connect.model_validate(await read_json(request, MAX_BODY_BYTES))
    except ValidationError:
        asked = _Connect()
    if asked.risk_read is not True:
        raise refuse(422, "risk_not_read", "Read the words about the risk, and tick the box.")
    async with write_session(turn=False) as db:
        await wa_link.start_pairing(db, user.email or "")
    refused: HTTPException | None = None
    try:
        answer = await wa_control.pair()
    except wa_control.ControlError as exc:
        refused = _control_refusal(exc)
    else:
        if answer.status == 409:
            refused = refuse(409, "exists", _REFUSALS["exists"][1])
        elif answer.status == 429:
            refused = refuse(429, "full", "WhatsApp is full for now. Try again later.")
    if refused is not None:
        # The service holds no pairing for this admin, so the row holds none.
        await _end_mine(user)
        raise refused
    record_admin_change(user.email, "org.team_chat_wa_pairing", "team_chat_wa:device")
    return await _status(user)


@router.post("/connect", summary="Start to connect the WhatsApp number")
async def connect_whatsapp(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _work(_connect(request, user))


async def _cancel(user: UserContext) -> dict[str, Any]:
    async with tenant_session() as db:
        row = await wa_link.status(db, user.email or "")
    if row.pairing_by_other:
        raise refuse(409, "pairing_by_other", _REFUSALS["pairing_by_other"][1])
    if row.mine:
        answer = await wa_control.cancel()
        # A cancel never logs a paired device out. Then the row waits for
        # the event ``connected`` of the service.
        if answer.body.get("state") == "none":
            await _end_mine(user)
    return await _status(user)


@router.post("/cancel", summary="Stop the connection that you started")
async def cancel_whatsapp(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    return await _work(_cancel(user))


# ── The groups ──────────────────────────────────────────────────────────────

#: The most groups that one answer of the service holds (``maxGroups`` of ``devices.go``).
MAX_LISTED = 2000


def _title(raw: Any) -> str:
    title = " ".join(str(raw or "").split())
    return title[:MAX_TITLE]


async def _groups(user: UserContext) -> dict[str, Any]:
    answer = await wa_control.groups()
    if answer.status == 409:
        raise refuse(409, "not_connected", "Connect the WhatsApp number first.")
    async with tenant_session() as db:
        linked = await wa_link.linked_groups(db)
        from_file = await chat_admin.file_groups(db)
        kept = await wa_link.kept_groups(db)
        # An unlink deletes these, also for an org that left the flag (§7.15.9).
        live_files = await files.live_counts(db)
        # It ends these too, also for an org that left their flag (§7.12.9).
        answers_on = await answer_settings.groups_on(db)

    def goes(channel: str) -> dict[str, Any]:
        """What an unlink of a linked group ends, beside its new messages."""
        count = live_files.get(channel, 0)
        return {**({"live_files": count} if count else {}),
                **({"answers_on": True} if channel in answers_on else {})}

    joined = answer.body.get("groups") or []
    out: list[dict[str, Any]] = []
    for group in joined:
        jid = str(group.get("id") or "")
        title = _title(group.get("title"))
        is_linked = jid in linked
        out.append({
            "id": jid, "title": title, "size": int(group.get("size") or 0),
            "linked": is_linked,
            "file_channel_id": None if is_linked else from_file.get(chat_admin.title_key(title)),
            # The channel of an earlier link. A link again uses it, with its readers.
            "kept_channel_id": None if is_linked else kept.get(jid),
            **(goes(linked[jid][0]) if is_linked else {}),
        })
    # A full answer of the service can leave a group out, so it proves no exit.
    if len(joined) < MAX_LISTED:
        here = {g["id"] for g in out}
        out += [{"id": jid, "title": _title(title), "size": 0, "linked": True, "left": True,
                 "file_channel_id": None, "kept_channel_id": None, **goes(channel)}
                for jid, (channel, title) in linked.items() if jid not in here]
    out.sort(key=lambda g: (g["title"].casefold(), g["id"]))
    found: dict[str, Any] = {"groups": out}
    # The chat tools read this list before a card, so it says too that Metorite keeps
    # the photos and the files (§7.15.9). Off the flag, the key is absent.
    if team_chats_files_allowed(user.organization_id):
        found["files_on"] = True
    # The same for the answers of Mira: another admin can turn them on at any minute.
    if team_chats_reply_allowed(user.organization_id):
        found["answers_open"] = True
    return found


@router.get("/groups", summary="The groups of the WhatsApp number")
async def read_whatsapp_groups(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _work(_groups(user))


# ── Link and unlink ─────────────────────────────────────────────────────────

class _Link(BaseModel):
    """The body of a link. ``keep_days`` null keeps the messages until the
    group is removed. An unknown key is a 422."""

    model_config = ConfigDict(extra="forbid")

    group_id: StrictStr
    title: StrictStr = ""
    readers: list[StrictStr] = []
    keep_days: StrictInt | None = store.DEFAULT_KEEP_DAYS
    notice_confirmed: StrictBool = False
    join_channel_id: StrictStr | None = None


async def _link(request: Request, user: UserContext) -> dict[str, Any]:
    try:
        asked = _Link.model_validate(await read_json(request, MAX_BODY_BYTES))
    except ValidationError:
        raise refuse(422, "bad_request", "The request holds a value that is not good.") from None
    if not [r for r in asked.readers if r.strip()]:
        raise refuse(422, "no_readers", "Name one person or more who can read this group.")
    if asked.notice_confirmed is not True:
        raise refuse(422, "no_notice", _REFUSALS["no_notice"][1])
    by = user.email or ""
    async with write_session(turn=True) as db:
        linked = await wa_link.link_group(
            db, by, asked.group_id, _title(asked.title), asked.readers,
            keep_days=asked.keep_days, notice_confirmed=True,
            join_channel_id=asked.join_channel_id)
        if linked.created and await chat_admin.title_taken(
                db, _title(asked.title), but=linked.channel_id):
            raise refuse(409, "title_taken", "You have a group with this name already.")
        chat = await chat_row(db, user, linked.channel_id)
    # A joined group keeps the period of its channel, so the audit row holds
    # the period of the channel and not the asked one.
    wa_link.record_link(by, linked, chat.get("keep_days") if isinstance(chat, dict) else None)
    # FO-77: who is in the group. The link stands without it, and Mira then
    # posts nothing there. Off its flag it asks for nothing.
    try:
        await refresh_people(linked.channel_id)
    except Exception as exc:  # the link is committed
        _log.warning("team_chats.people_at_link", channel_id=linked.channel_id,
                     error=type(exc).__name__)
    return {"chat": chat, "joined": linked.joined}


@router.post("/link", summary="Link one WhatsApp group")
async def link_whatsapp_group(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _work(_link(request, user))


class _Unlink(BaseModel):
    model_config = ConfigDict(extra="forbid")

    group_id: StrictStr


async def _unlink(request: Request, user: UserContext) -> dict[str, Any]:
    try:
        asked = _Unlink.model_validate(await read_json(request, MAX_BODY_BYTES))
    except ValidationError:
        raise refuse(422, "bad_request", "The request holds a value that is not good.") from None
    async with write_session(turn=False) as db:
        channel = await wa_link.linked_channel(db, store.group_jid(asked.group_id))
        if channel:
            # Before the lock of the channel, as in a match (task 7555).
            await team_people.before_group_goes(db, channel)
            await store.lock_channel(db, channel)
        ended = await wa_link.unlink_group(db, asked.group_id)
        if ended and channel:
            # FO-71b part 5: what Mira may share ends with the link, so a new
            # link starts with nothing and no old policy locks its team.
            await policy.delete_policy(db, channel)
    if not ended:
        raise refuse(404, "not_linked", "This group is not linked.")
    record_admin_change(user.email, "org.team_chat_unlinked",
                        f"team_chat:{channel}" if channel else "team_chat_wa:link")
    return {"status": "unlinked"}


@router.post("/unlink", summary="Stop the messages of one WhatsApp group")
async def unlink_whatsapp_group(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    return await _work(_unlink(request, user))


# ── Disconnect ──────────────────────────────────────────────────────────────

async def _team(request: Request, user: UserContext) -> dict[str, Any]:
    if not team_number_allowed(user.organization_id):
        raise refuse(404, "not_found", "There is nothing here.")
    try:
        asked = _Team.model_validate(await read_json(request, MAX_BODY_BYTES))
    except ValidationError:
        raise refuse(422, "bad_request", "Turn the messages on or off.") from None
    if asked.on and asked.risk_read is not True:
        raise refuse(422, "risk_not_read", "Read the words about the risk, and tick the box.")
    org = str(user.organization_id)
    async with write_session(turn=False) as db:
        done = await wa_link.set_team(db, org, on=asked.on)
    if done is None:
        raise refuse(409, "not_connected", "Connect the number first.")
    record_admin_change(user.email, "org.team_chat_wa_team_on" if asked.on
                        else "org.team_chat_wa_team_off", "team_chat_wa:device")
    # The gateway checks this switch before each send, so it holds from now on.
    # The service hears of it too, and hears it again after each connection.
    team_number.push_mode_soon(org)
    return await _status(user)


@router.post("/team", summary="Send messages to the team from the WhatsApp number")
async def set_whatsapp_team(
    request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Turn "Send to the team" on or off for the number of the company."""
    return await _work(_team(request, user))


async def _drop_files() -> None:
    """Delete each photo and file that the number brought, after the device row forgot its
    JID (team_chats.md §7.15.4). No new file comes in after that commit.

    It is its own transaction, because the number is out already. A fault here
    must not undo that state, and it must not wait for an ingest that waits for
    the device row. A fault that stays writes one error line for a person.
    """
    for left in range(FILE_DROP_TRIES - 1, -1, -1):
        try:
            async with write_session(turn=False) as db:
                await files.drop_all(db)
            return
        except Exception as exc:
            if not left:
                _log.error("team_chats.files_kept_after_disconnect",
                           organization_id=current_tenant(), error=type(exc).__name__)


async def _disconnect(user: UserContext) -> dict[str, Any]:
    await wa_control.logout()
    async with write_session(turn=False) as db:
        await wa_link.set_disconnected(db)
    await _drop_files()
    record_admin_change(user.email, "org.team_chat_wa_disconnected", "team_chat_wa:device")
    return await _status(user)


@router.post("/disconnect", summary="Log the WhatsApp number out")
async def disconnect_whatsapp(user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    return await _work(_disconnect(user))
