"""The team chats in My Day (TC-6, task 6078).

Spec: ``project-docs/specs/team_chats.md`` §6.3 and §7.8.

* ``GET /team-chats/my-day``: three items at most.
* ``POST /team-chats/insights/{id}/not-needed``: hide one item.
* ``POST /team-chats/insights/{id}/task``: make one private task of the member.

**Who sees an item.** Only a person who is on the list of the group at that
moment. Each route asks ``readable_channels`` in its own session. An insight
that the member does not read, an unknown id, a bad id and an insight of
another org give the same bytes (:func:`no_item`). The two writes change rows
of the member alone, so they need no right of an admin. They leave no audit
row, because a row would tell an admin that the insight exists.

**One task.** The mark of the member comes first, in the transaction of the
task. So a second press waits, and it gives the id of the first one. A fault
leaves no mark and no task. It sends no ``pm.task.created`` event: the payload
holds the title, and each member with Workflows reads the payload of a run. A task that the member deletes later stays the
answer, because the deletion was an act of the member too.
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from fastapi import Depends, HTTPException, Request, Response
from gateway.db import tenant_session
from gateway.routes.projects.core import acting_task_source
from gateway.routes.projects.personal import (
    create_personal_task,
    ensure_personal_project,
    load_default_status,
)
from gateway.routes.shell.cache import bump_member_safe
from gateway.routes.team_chats.core import answered, refuse, router, write_session
from gateway.routes.team_chats.upload import read_json
from gateway.team_channels import my_day
from gateway.team_channels.chat_read import readable_channels
from gateway.team_channels.store import clean_text
from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy.exc import IntegrityError

#: The longest title of a task.
MAX_TITLE = 200
#: The largest body of "Make a task": a title of 200 characters.
MAX_TASK_BYTES = 4 * 1024


class NewTask(BaseModel):
    """The body of "Make a task". An unknown key is a 422."""

    model_config = ConfigDict(extra="forbid")

    title: str


def no_item() -> HTTPException:
    """The ONE answer for an insight that the caller may not see."""
    return refuse(404, "no_item", "There is no such item here that you can read.")


@router.get("/my-day", summary="The team chats in My Day")
async def read_my_day(
    response: Response, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Three items at most. A member with no group gets the bytes of a reader
    with no item."""

    async def work() -> dict[str, Any]:
        async with tenant_session() as db:
            channels = await readable_channels(db, user.email or "")
            found = await my_day.items(db, channels, user.email or "")
        titles = {c.id: c.title for c in channels}
        return {"items": [{
            "id": i.id, "kind": i.kind, "label": i.label, "due_on": i.due_on,
            "sent_at": i.message.sent_at, "sender": i.message.sender, "body": i.message.body,
            "chat_id": i.message.channel_id, "chat_title": titles[i.message.channel_id],
            "message_id": i.message.id,
        } for i in found]}

    response.headers["Cache-Control"] = "no-store"
    return await answered(work())


async def _marked(db: Any, user: UserContext, insight_id: str, state: str) -> my_day.Mark:
    """The mark of the member, after the one read rule. Else the one 404."""
    email = user.email or ""
    channels = await readable_channels(db, email)
    marked = await my_day.mark(db, channels, insight_id, email, state=state)
    if marked is None:
        raise no_item()
    return marked


async def _not_needed(insight_id: str, user: UserContext) -> dict[str, Any]:
    async with write_session(turn=False) as db:
        await _marked(db, user, insight_id, "not_needed")
    return {"status": "not_needed"}


async def _title_of(request: Request) -> str:
    """The title, on one line, read after the flag."""
    body = await read_json(request, MAX_TASK_BYTES)
    try:
        raw = NewTask.model_validate(body).title
    except ValidationError:
        raw = ""
    title = " ".join(clean_text(raw, len(raw)).split())
    if not 1 <= len(title) <= MAX_TITLE:
        raise refuse(422, "bad_title", f"Give the task a name of 1 to {MAX_TITLE} characters.")
    return title


async def _make(insight_id: str, title: str, user: UserContext) -> dict[str, Any]:
    email = (user.email or "").strip().lower()
    async with write_session(turn=False) as db:
        marked = await _marked(db, user, insight_id, "task")
        if marked.task_id is not None:
            return {"task_id": marked.task_id}
        project_id = str((await ensure_personal_project(db, email)).id)
        status = await load_default_status(db, project_id)
        # The link and no word of the message: a task has other readers than
        # the group, such as the search and the chat of the member.
        link = f"/team-chats/{marked.channel_id}?message={marked.message_id}"
        task = await create_personal_task(
            db, email, project_id, project_id, str(status.id),
            {"title": title, "description": f"[Open the message]({link})",
             # Task 6270: a dispatched run or a sandbox call stamps `agent`.
             "source": acting_task_source(user, "manual")},
            announce=False)
        await my_day.keep_task(db, marked, str(task.id))
        return {"task_id": str(task.id)}


async def _task(insight_id: str, request: Request, user: UserContext) -> dict[str, Any]:
    title = await _title_of(request)
    try:
        made = await _make(insight_id, title, user)
    except IntegrityError:
        # Another request made the personal project of the member first.
        made = await _make(insight_id, title, user)
    # With no event, nothing else moves the version of My Day.
    await bump_member_safe(user.organization_id, user.email)
    return made


@router.post("/insights/{insight_id}/not-needed", summary="Hide one item of My Day")
async def hide_my_day_item(
    insight_id: str, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """It hides the item for this member only."""
    return await answered(_not_needed(insight_id, user))


@router.post("/insights/{insight_id}/task", summary="Make a task from one item of My Day")
async def make_my_day_task(
    insight_id: str, request: Request, user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """One private task in the personal project of the member."""
    return await answered(_task(insight_id, request, user))
