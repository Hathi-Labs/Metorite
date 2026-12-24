"""The shared part of the ``/team-chats`` routes (TC-2b, task 6043).

Spec: ``project-docs/specs/team_chats.md`` §7.2.

Rules that must stay true:

* **The flag comes first.** :func:`require_team_chats` is the first
  dependency of the router, so each route answers 404 while
  ``TEAM_CHATS_ORGS`` does not hold the org of the session. No route declares
  a body or a file, because FastAPI parses those before any dependency.
* **The right comes next.** Each write carries :data:`MANAGE`.
* **Each refusal has one shape** (:func:`refuse`), also the ones of FastAPI
  (:class:`ShapedRoute`). So the page always finds a code and a sentence.
* **A time holds its time zone** (:func:`moment`). "After 11 December" is
  another moment in India than in UTC.
* **One 404.** A group that the caller does not read, an unknown id, a bad id
  and a group of another org give the same bytes (:func:`no_chat`).
* **No value in a log.** The text of a database error holds the values of the
  statement: a title, an email, the words of a search. So each route runs its
  work in :func:`answered`, which turns that error into one with no value and
  with no link to the first one.
* The org and the member come from the session, never from the request (R5).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from acb_auth import UserContext, get_current_user, require_feature_router
from acb_common import db_busy
from acb_common.db import BackgroundSlotTimeout
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from gateway.db import tenant_session
from gateway.team_channels import answer_settings, chat_admin, wa_link
from gateway.team_channels.chat_read import ReadableChannel, readable_channels
from gateway.team_channels.flags import team_chats_allowed, team_chats_reply_allowed
from gateway.team_channels.ingest import IngestError
from gateway.team_channels.store import ReaderError, TeamChannelError, TeamStoreError
from gateway.team_channels.whatsapp_export import ExportError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

#: The right of each write (§4). It opens no message.
ACCESS_MANAGE = "admin:access:manage"


#: The feature of the page. A member with no chat has no team chat.
FEATURE = "chat"


# ── The refusals ────────────────────────────────────────────────────────────

def refuse(status: int, code: str, message: str, **more: Any) -> HTTPException:
    """The one shape of a refusal: ``{"detail": {"code", "message"}}``. The
    message is a sentence for the member."""
    headers = {"Retry-After": "5"} if status == 503 else None
    return HTTPException(
        status_code=status, detail={"code": code, "message": message, **more}, headers=headers)


def no_chat() -> HTTPException:
    """The ONE answer for a group that the caller may not see (§7.2 item 2)."""
    return refuse(404, "no_chat", "There is no team chat here that you can read.")


def busy() -> HTTPException:
    """An import of the org runs, or another write holds a row that this one
    needs."""
    return refuse(409, "busy", "Another change to your team chats runs now. "
                               "Try again in a minute.")


def moment(raw: str | None) -> datetime | None:
    """The time *raw*, in UTC, or 422 ``bad_time``. A time with no time zone
    is refused, because each reading of it would be a guess."""
    if raw is None or not raw.strip():
        return None
    try:
        at = datetime.fromisoformat(raw.strip())
        at = at.astimezone(UTC) if at.tzinfo is not None else None
    except (ValueError, OverflowError):
        at = None
    if at is None:
        raise refuse(422, "bad_time", "Give the time with its time zone, such as "
                                      "2026-12-11T09:00:00+05:30.")
    return at


#: The sentence of each refusal of the store, the parser and the form.
_WORDS: dict[str, tuple[int, str]] = {
    "bad_title": (422, "Give the group a name of 1 to 120 characters."),
    "bad_keep_days": (422, "Keep the messages for 30, 90 or 365 days, or until you remove "
                           "the group."),
    "no_readers": (422, "Name one person or more who can read this group."),
    "unknown_reader": (422, "A person in the list is not a member of your company."),
    "inactive_reader": (422, "A person in the list is not an active member."),
    ExportError.E_TOO_LARGE: (413, "The file is too large. Export the group without media."),
    ExportError.E_TOO_MANY_MESSAGES: (413, "The file holds too many messages."),
    ExportError.E_ZIP_BAD: (422, "The zip file is damaged. Export the group again."),
    ExportError.E_ZIP_ENCRYPTED: (422, "The zip file has a password. Export the group again."),
    ExportError.E_ZIP_NO_CHAT: (422, "The zip file holds no chat. Export the group from "
                                     "WhatsApp again."),
    ExportError.E_ZIP_MANY_CHATS: (422, "The zip file holds more than one chat. Add one group "
                                        "at a time."),
    ExportError.E_BAD_TIMEZONE: (422, "The time zone is not known."),
    "bad_tz": (422, "The time zone is not known."),
    ExportError.E_BAD_DATE_ORDER: (422, "The date order is dmy or mdy."),
}


def _refusal(exc: TeamChannelError | ExportError) -> HTTPException:
    code = exc.code
    if code == "no_channel":
        return no_chat()
    if isinstance(exc, TeamStoreError):
        return refuse(503, "store_failed", "This did not work. Try again in a minute.")
    if isinstance(exc, IngestError) or code not in _WORDS:
        return refuse(500, "import_failed",
                      "The import did not finish, and nothing was saved. Try again.")
    status, message = _WORDS[code]
    if isinstance(exc, ReaderError) and exc.emails:
        # Only a person with the right of a write gets here. A lone surrogate
        # has no UTF-8, so the answer shows a question mark for it.
        shown = [e.encode("utf-8", "replace").decode("utf-8") for e in exc.emails]
        return refuse(status, code, message, emails=shown)
    return refuse(status, code, message)


class TeamChatsDatabaseError(RuntimeError):
    """A database error. It holds the class and the SQLSTATE, and no value."""


def _database_answer(exc: SQLAlchemyError) -> Exception:
    """What a route raises for *exc*. It carries no value of the statement."""
    state = getattr(getattr(exc, "orig", None), "sqlstate", None)
    if state == "57014":  # query_canceled: the LOCAL time limit of the search
        return refuse(503, "search_timeout",
                      "This took too long. Choose one group, or fewer days.")
    # lock_not_available, the LOCAL `lock_timeout` of a write, or a deadlock.
    if state in ("55P03", "40P01"):
        return busy()
    if db_busy.is_db_unavailable(exc):
        db_busy.mark()
        return server_busy()
    return TeamChatsDatabaseError(f"{type(exc).__name__}:{state}")


def server_busy() -> HTTPException:
    return refuse(503, "db_busy", "The server is busy for a moment. Try again.")


async def answered[T](work: Awaitable[T]) -> T:
    """The result of *work*, or the answer for its failure.

    The raise is outside the ``except``, so the new error keeps no link to the
    old one. A traceback of the old one prints the values of the statement. A
    failure passes the end of the session block first, so a failed write
    leaves no row.
    """
    failed: Exception
    try:
        return await work
    except (TeamChannelError, ExportError) as exc:
        failed = _refusal(exc)
    except BackgroundSlotTimeout:
        failed = server_busy()
    except SQLAlchemyError as exc:
        failed = _database_answer(exc)
    raise failed


# ── The router ──────────────────────────────────────────────────────────────

async def require_team_chats(user: UserContext = Depends(get_current_user)) -> None:
    """404 unless ``TEAM_CHATS_ORGS`` holds the org of the session. Then 403
    for a member with no chat, in the one shape. ``require_feature_router``
    beside it is the gate of the platform, and its 403 is plain text."""
    if not team_chats_allowed(user.organization_id):
        raise refuse(404, "not_found", "There is nothing here.")
    if not user.has_permission(f"feature:{FEATURE}"):
        raise refuse(403, "not_allowed", "You do not have the chat, so you have no team chat.")


async def require_manage(user: UserContext = Depends(get_current_user)) -> None:
    """403 without :data:`ACCESS_MANAGE`."""
    if not can_manage(user):
        raise refuse(403, "not_allowed", "Only an admin can change the team chats.")


class ShapedRoute(APIRoute):
    """A route whose every refusal has the one shape. FastAPI answers a bad
    query value with a list, and the page finds no sentence in a list."""

    def get_route_handler(self) -> Callable[[Request], Awaitable[Response]]:
        handler = super().get_route_handler()

        async def shaped(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError:
                pass  # its text holds the value that came in
            raise refuse(422, "bad_request", "The request holds a value that is not good.")

        return shaped


router = APIRouter(
    prefix="/team-chats", tags=["team-chats"], route_class=ShapedRoute,
    dependencies=[Depends(require_team_chats), require_feature_router(FEATURE)],
)

#: The dependency of each write.
MANAGE = Depends(require_manage)


# ── The sessions ────────────────────────────────────────────────────────────

#: A write waits this long for a row that an import holds.
LOCK_MS = 5_000
#: ``SET LOCAL``: it ends with the transaction.
_LOCK_SQL = "SELECT set_config('lock_timeout', :ms, true)"


@asynccontextmanager
async def write_session(*, turn: bool) -> AsyncIterator[Any]:
    """One transaction of a write. With *turn* it also takes the one turn of
    the org (``chat_admin.take_turn``), and it answers 409 ``busy`` when
    another transaction holds it."""
    async with tenant_session() as db:
        await db.execute(text(_LOCK_SQL), {"ms": str(LOCK_MS)})
        if turn and not await chat_admin.take_turn(db):
            raise busy()
        yield db


async def title_free(db: Any, title: str, *, but: str | None = None) -> None:
    """409 ``title_taken`` when another active group has the title. Only in a
    ``write_session(turn=True)`` does the answer stay true."""
    if await chat_admin.title_taken(db, title, but=but):
        raise refuse(409, "title_taken", "You have a group with this name already.")


# ── What a caller sees ──────────────────────────────────────────────────────

def can_manage(user: UserContext) -> bool:
    return user.has_permission(ACCESS_MANAGE)


async def readable(db: Any, user: UserContext, chat_id: str) -> ReadableChannel:
    """The group, when the caller reads it. Else the one 404."""
    wanted = chat_id.strip().lower()
    for channel in await readable_channels(db, user.email or ""):
        if channel.id == wanted:
            return channel
    raise no_chat()


async def chat_rows(db: Any, user: UserContext, *, only: str | None = None) -> list[dict[str, Any]]:
    """Each group that the caller sees, or the one group *only*. An admin also
    sees the groups that they do not read, with the readers and the period of
    each one (§4)."""
    mine = await readable_channels(db, user.email or "")
    manage = can_manage(user)
    shown = await chat_admin.org_channels(db) if manage else mine
    shown = [c for c in shown if only in (None, c.id)]
    ids = [c.id for c in shown]
    extents = await chat_admin.extents(db, ids)
    readers = await chat_admin.readers_of(db, ids) if manage else {}
    reads = {c.id for c in mine}
    # A group with an open link of Connect WhatsApp gets new messages live
    # (TC-9a). Only the shown groups, so it tells nobody of another group.
    live = set(await wa_link.linked_channels(db)) if ids else set()
    # FO-71b part 5: an admin also sees if Mira answers in a linked group.
    answers = (await answer_settings.states(db)
               if manage and live and team_chats_reply_allowed(user.organization_id) else {})
    out: list[dict[str, Any]] = []
    for c in shown:
        extent = extents[c.id]
        row: dict[str, Any] = {
            "id": c.id, "title": c.title, "kind": c.kind,
            "message_count": extent.message_count,
            "first_at": extent.first_at, "last_at": extent.last_at,
            "can_read": c.id in reads,
            "live": c.id in live,
        }
        if manage:
            row["keep_days"] = c.keep_days
            row["readers"] = [{"email": r.email, "name": r.name, "active": r.active}
                              for r in readers[c.id]]
            if c.id in answers:
                row["answers"] = answers[c.id]
        out.append(row)
    return out


async def chat_row(db: Any, user: UserContext, chat_id: str) -> dict[str, Any]:
    """The one group *chat_id*, as :func:`chat_rows` shows it."""
    rows = await chat_rows(db, user, only=chat_id)
    if not rows:
        raise no_chat()
    return rows[0]
