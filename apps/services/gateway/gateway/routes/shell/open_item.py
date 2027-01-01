"""``POST /shell/feed/open-item``: where the link of a Reach message goes (WN-4).

Spec: ``project-docs/specs/proactive_reach.md`` §9.4. A WhatsApp nudge links
each item by its key (``reach/item_link.py``). The page ``/open`` posts the key
here and goes to the ``href`` of the answer.

1. The key counts only when Reach planned a message with that item for the
   signed-in member, in the bound organization, in the last 30 days.
2. A batch card opens My Day, and a reminder opens its own link
   (``item_chat.other_place``). A request opens the link that it recorded.
3. With ``ITEM_CHAT_ORGS`` on, the item opens in its one chat (NDG-3, D276).
4. Else the server reads the item again as the member (``feed.read_item``) and
   answers the item's own link in its app.
5. A task with no card any more opens as a task, when the member may see it.

A wrong key, the key of another member, the key of another company, a lost
grant and a closed item that is not a task give the same 404, so the answer
tells nobody that an item exists. A closed task still opens as a task. A source that does not answer gives 503. The route sends no
message. It notes the time of the first tap for the operator report (WN-9). With the item chat on, it can make the chat and mark the card as seen,
as a tap on the card does.

**Dark.** ``REACH_LINK_ORGS`` is empty, so no message holds such a link. The
route answers 404 unless Reach, the card push (NDG-5) or the item chat is on for
the org. So a link
that was sent still opens after the flag goes off.
The org and the member come from the session, never from the body (R5).

Fences: ``tests/unit/test_reach_open_link.py`` (pure) and
``tests/unit/test_reach_open_link_r8.py`` (the real database, two companies).
"""

from __future__ import annotations

import logging
import re
from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException
from gateway.db import tenant_session
from gateway.reach import flags, outbox, requests
from gateway.reach.item_link import KEY_PATTERN
from gateway.reach.push_message import MY_DAY_URL
from gateway.routes.projects import core
from gateway.routes.shell import feed, item_chat, needs, state
from gateway.routes.shell.search import router
from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)


_UUID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class OpenItemIn(BaseModel):
    """The one field that the client sends."""

    model_config = ConfigDict(extra="forbid")

    item: str = Field(pattern=KEY_PATTERN)


async def _require_on(user: UserContext = Depends(get_current_user)) -> None:
    """404 before FastAPI checks the body: a dark route says nothing. A signed
    agent has no messages of its own."""
    org = getattr(user, "organization_id", None)
    if (getattr(user, "agent", None) is not None or not user.email
            or not (flags.org_allowed(org) or flags.card_push_allowed(org)
                    or item_chat.item_chat_allowed(org))):
        raise HTTPException(status_code=404, detail="Not Found")


def _gone() -> HTTPException:
    return HTTPException(status_code=404, detail=item_chat.GONE)


def _answer(href: str, *, session_id: str | None = None, closed: bool = False) -> dict[str, Any]:
    return {"href": href, "session_id": session_id, "closed": closed}


@router.post("/feed/open-item", dependencies=[Depends(_require_on)],
             summary="Open the item of a Reach link (WN-4)")
async def open_item(body: OpenItemIn,
                    user: UserContext = Depends(get_current_user)) -> dict[str, Any]:
    """See the module docstring. ``href`` is a path in the app."""
    org, member = str(user.organization_id), str(user.email)
    try:
        signal_id = await outbox.signal_of_key(org, member, body.item)
        if signal_id is None:
            raise _gone()
        await outbox.mark_opened(org, member, body.item)
        return await _open(user, org, member, signal_id)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("shell.open_item failed", extra={"error": type(exc).__name__})
        raise HTTPException(status_code=503, detail=item_chat.TRY_AGAIN) from exc


async def _task_href(user: UserContext, signal_id: str) -> str | None:
    """The task of the signal, when the member may see it now, or None.

    A card ends before its task does: a block starts, or the member reads the
    mention in the bell. The task is then still the right place."""
    task_id = signal_id.removeprefix("tasks:")
    if (task_id == signal_id or not _UUID.fullmatch(task_id)
            or not user.has_permission("feature:projects")):
        return None
    async with tenant_session() as db:
        vis = await core.resolve_visibility(db, user)
        try:
            await core.load_visible_task(db, vis, task_id)
        except HTTPException:
            return None
    return needs.task_href(task_id)


async def _open(user: UserContext, org: str, member: str, signal_id: str) -> dict[str, Any]:
    place = item_chat.other_place(signal_id)
    if place is not None:
        return _answer(place)
    if signal_id.startswith(requests.SIGNAL_PREFIX):
        href = await requests.href_of(org, member, signal_id)
        if href is None:
            raise _gone()
        return _answer(href)
    # A question of a chat opens that chat, with the flag of the item chat off too.
    in_chat = (item_chat.item_chat_allowed(org)
               and re.fullmatch(state.SIGNAL_ID_PATTERN, signal_id) is not None)
    if ((in_chat or signal_id.startswith(item_chat.CHAT_PREFIX))
            and user.has_permission("feature:chat")):
        try:
            got = await item_chat._open_item(user, org, member, signal_id)
        except HTTPException as exc:
            if exc.status_code not in (404, 503):
                raise
            failed = exc.status_code == 503
        else:
            return _answer(got["href"], session_id=got["session_id"], closed=got["closed"])
    else:
        found = await feed.read_item(user, signal_id, needs._now())
        if found.card is not None:
            return _answer(found.card.get("href") or MY_DAY_URL)
        failed = found.failed
    task = await _task_href(user, signal_id)
    if task is not None:
        return _answer(task)
    if failed:  # a source did not answer, so the item may be open
        raise HTTPException(status_code=503, detail=item_chat.TRY_AGAIN)
    raise _gone()
