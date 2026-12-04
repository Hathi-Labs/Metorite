"""The four lifecycle writes of the ``notes`` pack (task 4645, P-4e3).

Spec: ``project-docs/specs/chat_parity.md`` section 6.4. A member makes or
deletes one of the own meetings, or decides one action item, from the chat.
Each tool sends one route of ``gateway/routes/notes/``:

* :func:`notes_create_meeting` sends ``POST /notes/meetings``.
* :func:`notes_delete_meeting` sends ``DELETE /notes/meetings/{id}``.
* :func:`notes_approve_action` sends ``POST /notes/actions/{id}/approve``.
* :func:`notes_reject_action` sends ``POST /notes/actions/{id}/reject``.

**The idiom of task 4345.** This module uses the helpers of
``notes_meeting_write_tools`` and ``notes_write_tools``: one request as the
member, one card through ``request_confirmation`` with ``fenced=True``, and a
second read after the approve. It adds no second card path.

**The server decides each right.** The delete route checks the owner with
``core.load_owned_meeting``. The two action routes check the owner of the
meeting of the item with ``OWNED_MEETING_PREDICATE`` (``actions._load_action``).
Each route opens a session that ``tenant_session`` binds to the tenant. A
meeting or an item of another member answers 404, and the tool shows no card.
No tool takes an org, a caller or an owner argument (R5). Each id must be one
UUID, and it goes through ``urllib.parse.quote``.

**An action item is read through its meeting.** No route reads one item. So
the two action tools take the meeting id too, and read the item from
``GET /notes/meetings/{id}/actions``, which checks the owner. An item that is
not in that list gets no card.

**The card shows what the route writes.**

* Create: the title, the kind, the template and the planned time that the
  route stores. The tool sends a title as the route stores it and a template
  that ``GET /notes/templates`` names. It sends no planned time, so the card
  shows "(no time)". On current ``main`` the route binds the time as text to
  ``CAST(:scheduled AS TIMESTAMPTZ)``, and asyncpg refuses text there. So a
  create with a time answers 500 (the R8 run of task 4645 found it).
* Delete: the title, the date, the status and the count of each thing that
  goes with the meeting. The card says that the delete cannot be undone.
* Approve: the title and the notes of the task that the route writes, built
  as ``actions._create_task_from_action`` builds them. The route makes a task
  for each kind of item, and it sends no email and writes no document. The
  card of an email item or a document item says so. A task title or task
  notes that a card cannot show as they are get no card.
* Reject: the item, its kind and its meeting. A rejection has no undo.

Each tool refuses an item that is decided already. The approve route would
make a task from a rejected item, and it would replace the reference of a sent
email.

**Side effects.** No route reaches a person or spends money. The approve
route makes one task in the member's own personal project, through the one
task seam. That task emits ``pm.task.created`` as a typed task does. The
delete route removes the recording files and writes one audit row.

**A held chat.** The tools say ``read_only=False`` and the owner of the pack is
``org-admin``, so ``egress.HELD_WRITE_OWNERS`` holds them off. No list changed.

**No stored text in a result.** The card shows the stored values to the member.
A result names the ids only.

Fences: ``tests/unit/test_notes_meeting_lifecycle_tools.py`` and
``tests/unit/test_notes_meeting_lifecycle_tools_r8.py``.
"""

from __future__ import annotations

from typing import Any, Literal

from acb_skills import notes_meeting_write_tools as mw
from acb_skills import notes_read_tools as reads
from acb_skills import notes_write_tools as nw
from acb_skills.tool_annotations import annotate

__all__ = [
    "NOTES_MEETING_LIFECYCLE_TOOLS",
    "notes_approve_action",
    "notes_create_meeting",
    "notes_delete_meeting",
    "notes_reject_action",
]

#: The kinds of a new meeting that the Notes app sends (``notes/page.tsx``).
PLATFORMS: dict[str, str] = {
    "other": "a meeting that you prepare: you write the agenda and the brief first",
    "in_person": "a meeting in the room, that you record in the Notes app",
    "upload": "a meeting for a recording that you upload in the Notes app",
}
#: ``actions._create_task_from_action`` keeps this many characters of an item.
MAX_TASK_TITLE = 500

_BAD_ACTION_ID = ("action_id is the id of one action item, as notes_meeting_actions shows "
                  "it. Nothing was changed.")
_NO_ITEM = ("No action item with that id is in that meeting, so nothing was changed. Read "
            "notes_meeting_actions for the ids.")
_DECIDED = ("This action item is decided already (status {status}). Nothing was changed. "
            "The Notes app shows what it became.")
#: Task 4862: the route marks a held email item with ``held`` (task 4829).
#: The approve route refuses it, so approve shows no card. Reject stays open.
_HELD = ("Metorite holds this action item as a possible repeat of an email of this "
         "meeting that was sent or drafted already. Approve refuses it, so nothing was "
         "changed. Look in the Sent and Drafts folders of the mailbox. Reject the item "
         "to close it.")
_WONT_SHOW = ("The text of this action item cannot show as it is on a card, so nothing was "
              "made. Approve it in the Notes app.")
_ITEM_MOVED = ("The action item changed while the card waited. Nothing was changed. "
               "Ask again.")
_MEETING_MOVED = ("Your meeting changed, or it is gone, while the card waited. Nothing was "
                  "deleted. Ask again.")
_NO_TITLE = "title: Send a title. Nothing was saved."
_DELETE_MINE = "Your own meeting. No other member's meeting goes."
_DELETE_SHARED = ("This meeting has no owner, so each member of your organization with "
                  "Notes can open it. The delete removes it for each of them.")
_FOR_GOOD = ("The delete removes the meeting and all that it holds, for good. It cannot be "
             "undone. Notes also removes the recording files. No one else is told.")
_ITEM_NOTE = ("The item text came from your meeting, and people in the call or the AI "
              "notes may have written it.")

#: The fields of an item that the second read compares.
_ITEM_FIELDS = ("description", "confidence", "status", "due_hint", "kind",
                "resulting_task_id", "dispatch_ref")


# ── The reads ───────────────────────────────────────────────────────────────


def _aid(raw: Any) -> str:
    aid = reads._meeting_id(raw)
    if aid is None:
        raise nw._Refused(_BAD_ACTION_ID)
    return aid


async def _actions(mid: str) -> list[dict[str, Any]]:
    """The action items of the meeting, as the owner-checked list gives them."""
    data = await mw._call("GET", reads._meeting_path("/notes/meetings/{}/actions", mid))
    if not isinstance(data, list):
        raise nw._Refused(nw._SHAPE)
    return [r for r in data if isinstance(r, dict)]


async def _item(mid: str, aid: str) -> dict[str, Any]:
    for row in await _actions(mid):
        if str(row.get("id") or "") == aid:
            return row
    raise nw._Refused(_NO_ITEM)


def _open_item(row: dict[str, Any], *, approve: bool = False) -> None:
    """Refuse an item that is decided already. Refuse an approve of a held item."""
    if (row.get("status") != "draft" or row.get("resulting_task_id")
            or row.get("dispatch_ref")):
        raise nw._Refused(_DECIDED.format(status=reads._line(row.get("status") or "unknown", 40)))
    if approve and row.get("held") is True:
        raise nw._Refused(_HELD)


def _kind(row: dict[str, Any]) -> str:
    kind = str(row.get("kind") or "task")
    return kind if kind in ("task", "email", "document") else "task"


def _same_item(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return all(a.get(f) == b.get(f) for f in _ITEM_FIELDS)


def _gone(exc: nw._Refused) -> nw._Refused:
    """The refusal of an action route. A 404 there means the item is gone."""
    if exc.result.get("status") == 404:
        return nw._Refused(_NO_ITEM, status=404)
    return exc


# ── POST /notes/meetings ────────────────────────────────────────────────────


@annotate(read_only=False, idempotent=False, open_world=False)
async def notes_create_meeting(
    title: str, platform: Literal["other", "in_person", "upload"] = "other",
    template_key: str | None = None,
) -> dict[str, Any]:
    """Create one draft meeting in your own Notes library after one card. platform: other (you prepare it), in_person (you record it in the room) or upload (you upload a recording). template_key is a key that notes_templates shows. The meeting has no planned time. The tool starts no notetaker and invites no one."""
    try:
        nw._headers()
        name = nw._clean("title", title, mw.MAX_TITLE)
        if not name:
            raise nw._Refused(_NO_TITLE)
        if platform not in PLATFORMS:
            raise nw._Refused(nw._BAD.format(
                field="platform", why="Send " + ", ".join(PLATFORMS) + "."))
        template = str(template_key or "").strip() or None
        if template is not None and template not in await mw._template_keys():
            raise nw._Refused(nw._BAD.format(
                field="template_key", why="Send a template key that notes_templates shows."))
        rows = [
            ("title", f"Title: «{name}»"),
            ("platform", f"Kind: «{platform}», {PLATFORMS[platform]}"),
            ("template_key", f"Template: «{template}»" if template
             else "Template: (none, so Notes uses its default template)"),
            ("scheduled_at", "Planned for: (no time)"),
        ]
        await mw._ask(
            "Create this meeting?", f"Title: {name}",
            "A new draft meeting in your own Notes library. Only you can open it. It "
            "starts no notetaker, joins no call and invites no one. Approve to create it. "
            "Reject to create nothing.", rows)
        data = await mw._call("POST", "/notes/meetings", {
            "title": name, "platform": platform, "template_key": template,
            "scheduled_at": None}, act="new meeting")
    except nw._Refused as exc:
        return exc.result
    mid = str(data.get("id") or "") if isinstance(data, dict) else ""
    return nw._done("The meeting is created.", meeting_id=mid or None)


# ── DELETE /notes/meetings/{id} ─────────────────────────────────────────────


def _what_goes(meeting: dict[str, Any], actions: list[dict[str, Any]]) -> dict[str, Any]:
    """What the delete removes, from the two owner-checked reads. The second
    read after the approve must give the same view."""
    def ids(key: str) -> list[str]:
        raw = meeting.get(key)
        return sorted(str(r.get("id", r.get("idx"))) for r in raw
                      if isinstance(r, dict)) if isinstance(raw, list) else []
    return {
        "title": meeting.get("title"), "status": meeting.get("status"),
        "scheduled_at": meeting.get("scheduled_at"), "start_at": meeting.get("start_at"),
        "owner_email": meeting.get("owner_email"),
        "recordings": ids("recordings"), "segments": ids("segments"),
        "has_notes": bool(meeting.get("has_notes")),
        "has_summary": bool(meeting.get("summary_md")),
        "actions": sorted(str(a.get("id") or "") for a in actions),
        "drafts": sum(1 for a in actions if a.get("status") == "draft"),
        "attendees": len(meeting.get("attendees") or []),
    }


def _yes(flag: bool) -> str:
    return "yes" if flag else "no"


@annotate(read_only=False, destructive=True, idempotent=False, open_world=False)
async def notes_delete_meeting(meeting_id: str) -> dict[str, Any]:
    """Delete one of your meetings for good after one card: its recordings, transcript, notes, summary and action items go with it. It cannot be undone. Tasks that you made from its action items stay."""
    try:
        nw._headers()
        mid = mw._mid(meeting_id)
        meeting = await mw._meeting(mid)
        view = _what_goes(meeting, await _actions(mid))
        rows = [("meeting", f"Meeting: {mw._shown(view['title'])}")]
        if view["scheduled_at"]:
            rows.append(("date", f"Planned for: {mw._shown(view['scheduled_at'])}"))
        if view["start_at"]:
            rows.append(("date", f"Started: {mw._shown(view['start_at'])}"))
        rows += [
            ("status", f"Status: {mw._shown(view['status'])}"),
            ("recordings", f"Recordings that go: {len(view['recordings'])}"),
            ("segments", f"Transcript segments that go: {len(view['segments'])}"),
            ("note", f"An edited note goes: {_yes(view['has_notes'])}"),
            ("summary", f"An AI summary goes: {_yes(view['has_summary'])}"),
            ("actions", f"Action items that go: {len(view['actions'])}, of which "
                        f"{view['drafts']} are not decided"),
            ("attendees", f"Attendees on the list: {view['attendees']}"),
        ]
        whose = _DELETE_SHARED if view["owner_email"] is None else _DELETE_MINE
        await mw._ask(
            "Delete this meeting for good?", "This cannot be undone.",
            " ".join([whose, _FOR_GOOD, "Tasks that you made from its action items stay.",
                      "Reject to keep the meeting."]), rows)
        try:
            again = _what_goes(await mw._meeting(mid), await _actions(mid))
        except nw._Refused:
            raise nw._Refused(_MEETING_MOVED, decision="approved") from None
        if again != view:
            raise nw._Refused(_MEETING_MOVED, decision="approved")
        await mw._call("DELETE", reads._meeting_path("/notes/meetings/{}", mid),
                       act="delete of the meeting")
    except nw._Refused as exc:
        return exc.result
    return nw._done("The meeting is deleted.", meeting_id=mid)


# ── POST /notes/actions/{id}/approve and /reject ────────────────────────────


def _task_of(row: dict[str, Any]) -> tuple[str, str]:
    """``(title, notes)`` of the task, as ``_create_task_from_action`` builds
    them from the stored item."""
    title = str(row.get("description") or "")[:MAX_TASK_TITLE]
    notes = f"From meeting notes. Confidence {float(row.get('confidence') or 0.0):.0%}."
    if row.get("due_hint"):
        notes += f" Due (as stated): {row['due_hint']}."
    return title, notes


def _whole(text: str) -> str:
    """*text* between « and », or a refusal when the card would change it."""
    if mw._shown(text) != f"«{text}»":
        raise nw._Refused(_WONT_SHOW)
    return f"«{text}»"


def _item_rows(meeting: dict[str, Any], row: dict[str, Any]) -> list[tuple[str, str]]:
    rows = [("meeting", f"Meeting: {mw._shown(meeting.get('title'))}"),
            ("kind", f"Kind of item: {_kind(row)}")]
    if row.get("due_hint"):
        rows.append(("due", f"Due, as the meeting said it: {mw._shown(row['due_hint'])}"))
    return rows


_KIND_WORDS = {
    "task": "",
    "email": ("This is an email item. Approve makes a task from it. It sends no email and "
              "makes no draft. To send the email, use the Notes app."),
    "document": ("This is a document item. Approve makes a task from it. It writes no "
                 "document. To write the document, use the Notes app."),
}


@annotate(read_only=False, idempotent=False, open_world=False)
async def notes_approve_action(meeting_id: str, action_id: str) -> dict[str, Any]:
    """Approve one action item of one of your meetings after one card: it becomes one task in your own task list, in the Inbox. Send the ids that notes_meeting_actions shows. It sends no email and writes no document, for each kind of item. An item that is decided already is refused."""
    try:
        nw._headers()
        mid = mw._mid(meeting_id)
        aid = _aid(action_id)
        meeting = await mw._meeting(mid)
        row = await _item(mid, aid)
        _open_item(row, approve=True)
        title, notes = _task_of(row)
        rows = [*_item_rows(meeting, row),
                ("task_title", f"New task title: {_whole(title)}"),
                ("task_notes", f"New task notes: {_whole(notes)}")]
        size = len(str(row.get("description") or ""))
        if size > MAX_TASK_TITLE:
            rows.append(("task_title", f"The item has {size} characters. The task title "
                                       f"holds the first {MAX_TASK_TITLE} only."))
        note = [mw._whose(meeting), _KIND_WORDS[_kind(row)],
                "Approve makes one task in your own task list, in the Inbox of Tasks. No "
                "one else gets the task. The item then shows as created.",
                _ITEM_NOTE, "Reject to leave the item as it is."]
        await mw._ask("Make a task from this action item?", f"Kind: {_kind(row)}",
                      " ".join(n for n in note if n), rows)
        if not _same_item(await _item(mid, aid), row):
            raise nw._Refused(_ITEM_MOVED, decision="approved")
        try:
            data = await mw._call("POST", reads._meeting_path("/notes/actions/{}/approve", aid),
                                  act="approve of the action item")
        except nw._Refused as exc:
            raise _gone(exc) from None
    except nw._Refused as exc:
        return exc.result
    task = data.get("resulting_task_id") if isinstance(data, dict) else None
    return nw._done("The task is made.", meeting_id=mid, action_id=aid,
                    task_id=str(task) if task else None)


@annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def notes_reject_action(meeting_id: str, action_id: str) -> dict[str, Any]:
    """Reject one action item of one of your meetings after one card: it makes no task and sends nothing. Send the ids that notes_meeting_actions shows. A rejection has no undo. An item that is decided already is refused."""
    try:
        nw._headers()
        mid = mw._mid(meeting_id)
        aid = _aid(action_id)
        meeting = await mw._meeting(mid)
        row = await _item(mid, aid)
        _open_item(row)
        rows = [*_item_rows(meeting, row),
                ("item", f"Action item: {mw._shown(row.get('description'))}")]
        await mw._ask(
            "Reject this action item?", f"Kind: {_kind(row)}",
            " ".join([mw._whose(meeting), "Reject marks the item as rejected. It makes no "
                      "task and sends nothing. The Notes app has no undo for "
                      "it.", _ITEM_NOTE, "Reject the card to leave the item as it is."]), rows)
        if not _same_item(await _item(mid, aid), row):
            raise nw._Refused(_ITEM_MOVED, decision="approved")
        try:
            await mw._call("POST", reads._meeting_path("/notes/actions/{}/reject", aid),
                           act="rejection of the action item")
        except nw._Refused as exc:
            raise _gone(exc) from None
    except nw._Refused as exc:
        return exc.result
    return nw._done("The action item is rejected.", meeting_id=mid, action_id=aid)


#: The lifecycle writes of the ``notes`` pack, in the order of its skill family.
NOTES_MEETING_LIFECYCLE_TOOLS = (
    notes_create_meeting, notes_delete_meeting, notes_approve_action, notes_reject_action,
)
