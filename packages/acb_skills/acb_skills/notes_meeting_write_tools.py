"""The seven meeting writes of the ``notes`` pack (task 4345, P-4e-2).

Spec: ``project-docs/specs/chat_parity.md`` section 6.4. A member changes one
of the own meetings from the chat. Each tool sends one route of
``gateway/routes/notes/``:

* :func:`notes_update_meeting` sends ``PATCH /notes/meetings/{id}``.
* :func:`notes_set_meeting_note` sends ``PUT /notes/meetings/{id}/note``.
* :func:`notes_set_meeting_scratch` sends ``PUT /notes/meetings/{id}/scratch``.
* :func:`notes_set_meeting_brief` sends ``PUT /notes/meetings/{id}/brief``.
* :func:`notes_set_meeting_agenda` sends ``PUT /notes/meetings/{id}/agenda``.
* :func:`notes_set_meeting_attendees` sends ``PUT /notes/meetings/{id}/attendees``.
* :func:`notes_name_meeting_speakers` sends ``PUT /notes/meetings/{id}/speakers``.

**The server decides each right.** Each route checks the owner of the meeting
with ``core.load_owned_meeting`` or with ``OWNED_MEETING_PREDICATE`` in its
UPDATE, in a session that ``tenant_session`` binds to the tenant. A meeting of
another member answers 404. Each tool calls the route over HTTP as the member
of the run, with the idiom of ``notes_write_tools``. No tool takes an org, a
caller or an owner argument (R5). A meeting id must be one UUID, and it goes
through ``urllib.parse.quote``.

**One card for each write.** The tool reads the stored row first and shows ONE
card. The card holds the row that the route will write, built from the read of
the server and the checked input, never from a row that the model sent back. A
PUT that replaces a whole text or list shows the old value and the new value.
The tool reads again after the approve, and it writes nothing when the row
moved. A new text shows whole, or the tool shows no card. An old text that is
too long for the card shows its first part, and the card says how much it does
not show.

**The card shows what the route stores.** Each tool sends a value that the
route stores as it is. A value that the route would cut or drop is refused
before the card. The route strips one bullet from the start of an agenda
title, and the tool strips each such bullet itself. So the card shows the title
that the route stores. The speaker route replaces the whole map, so the tool
sends each name that the member did not name as it read it.

**A list that the model could not read whole.** ``notes_meeting`` shows the
first 20 attendees only. So the attendee write refuses a save that removes an
attendee after the first 20. A meeting with no owner (a row from before
migration 95) is open to each member of the organization, and its card says
so.

**Side effects.** No route reaches a person, spends money or writes memory. The
agenda and the brief routes drop the copilot cache of the meeting. A card names
an effect that comes later: the copilot of a live meeting, the follow-up email
to an attendee address, and the names in the notes.

**A held chat.** The tools say ``read_only=False`` and the owner of the pack is
``org-admin``, so ``egress.HELD_WRITE_OWNERS`` holds them off. No list changed.

**No stored text in a result.** The card shows the stored values to the member.
A result names the fields, the counts and the id only.

Fences: ``tests/unit/test_notes_meeting_write_tools.py`` and
``tests/unit/test_notes_meeting_write_tools_r8.py``.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime
from typing import Any

from acb_common.card_body import CARD_CLIP, one_line

from acb_skills import notes_read_tools as reads
from acb_skills import notes_write_tools as nw
from acb_skills.hidden_text import strip_hidden
from acb_skills.tool_annotations import annotate

__all__ = [
    "NOTES_MEETING_WRITE_TOOLS",
    "notes_name_meeting_speakers",
    "notes_set_meeting_agenda",
    "notes_set_meeting_attendees",
    "notes_set_meeting_brief",
    "notes_set_meeting_note",
    "notes_set_meeting_scratch",
    "notes_update_meeting",
]

#: The longest new text of each route. The brief route cuts a longer brief in
#: silence (``copilot_context._MAX_BRIEF_CHARS``), so the tool refuses it.
MAX_NOTE = 2400
MAX_SCRATCH = 2400
MAX_BRIEF = 1200
MAX_TITLE = 200
#: The agenda limits of ``copilot_agenda.normalize_agenda``.
MAX_AGENDA_ITEMS = 12
MAX_AGENDA_TITLE = 120
MAX_AGENDA_NOTES = 300
#: The most attendees, and the longest name, address and speaker label.
MAX_ATTENDEES = 50
MAX_NAME = 120
MAX_EMAIL = 254
MAX_LABEL = 40
#: The characters of an old text that a card shows at most.
OLD_BUDGET = 900

#: The bullet that ``normalize_agenda`` strips from the start of a title.
_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s*")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

_NOT_FOUND = ("No meeting with that id is in your library, so nothing was saved. Read "
              "notes_meetings for the ids.")
_SAME = "Your meeting holds this already. Nothing was saved."
_BAD_ID = ("meeting_id is the id of one meeting, as notes_meetings shows it. "
           "Nothing was saved.")
_NOTE_CARD = "Your own meeting. No other member's meeting changes."
_SHARED_CARD = ("This meeting has no owner, so each member of your organization with "
                "Notes can open and change it. The save changes it for each of them.")
_WONT_FIT = ("This change does not fit on one card, so nothing was saved. Send a shorter "
             "text or a shorter list, or make the change in the Notes app.")
_HIDDEN_ROWS = ("This save removes attendees after the first {n}, and notes_meeting does "
                "not show those. Nothing was saved. Make this change in the Notes app.")
_TWO_LABELS = ("names: two labels are the same label after the spaces are removed. "
               "Send each label once. Nothing was saved.")
_DATA_NOTE = ("The old text came from your meeting, and people in the call or the AI "
              "notes may have written it.")
_LIST_NOTE = ("The rows now came from your meeting or its invite, and other people may "
              "have written them.")
_APPROVE = "Approve to save. Reject to keep the meeting as it is."


# ── The reads ───────────────────────────────────────────────────────────────


def _mid(raw: Any) -> str:
    mid = reads._meeting_id(raw)
    if mid is None:
        raise nw._Refused(_BAD_ID)
    return mid


async def _call(method: str, path: str, body: Any = None, act: str = "") -> Any:
    """One request through ``notes_write_tools._send``. A 404 of a meeting
    route reads as the fixed refusal: the route does not tell a meeting of
    another member from no meeting."""
    try:
        return await nw._send(method, path, body, act=act)
    except nw._Refused as exc:
        if exc.result.get("status") == 404:
            raise nw._Refused(_NOT_FOUND, status=404) from None
        raise


async def _meeting(mid: str) -> dict[str, Any]:
    """The meeting as ``GET /notes/meetings/{id}`` gives it to the owner."""
    data = await _call("GET", reads._meeting_path("/notes/meetings/{}", mid))
    if not isinstance(data, dict) or str(data.get("id") or "") != mid:
        raise nw._Refused(nw._SHAPE)
    return data


def _whose(meeting: dict[str, Any]) -> str:
    """The first words of a card: whose meeting this is, from the server read."""
    return _SHARED_CARD if meeting.get("owner_email") is None else _NOTE_CARD


async def _ask(title: str, detail: str, note: str, rows: list[tuple[str, str]]) -> None:
    """``notes_write_tools._decide`` with the refusal of a meeting card that
    does not fit. A whole replace cannot "change less at a time"."""
    try:
        await nw._decide(title, detail, note, rows)
    except nw._Refused as exc:
        if exc.result.get("error") == nw._WONT_FIT:
            raise nw._Refused(_WONT_FIT) from None
        raise


def _old_budget(note: str, new_rows: list[tuple[str, str]]) -> int:
    """The characters of the old text that fit beside the whole new text. The
    rest of the old text gets the row that says how much the card does not
    show."""
    used = len(note) + sum(len(line) + 1 for _key, line in new_rows)
    return max(0, min(OLD_BUDGET, CARD_CLIP - used - 300))


# ── The values ──────────────────────────────────────────────────────────────


def _shown(value: Any) -> str:
    """A stored value on one line of a card, with no « or », or ``(empty)``."""
    if value is None or value == "":
        return "(empty)"
    text = one_line(strip_hidden(str(value))).replace("«", "").replace("»", "")
    return f"«{text}»" if text else "(empty)"


def _old_text(label: str, key: str, old: Any,
              budget: int = OLD_BUDGET) -> list[tuple[str, str]]:
    """The rows of an old text that the write replaces, line by line. When the
    text is longer than :data:`OLD_BUDGET`, the card shows the first part and
    a row says how many characters it does not show."""
    text = strip_hidden(str(old or "")).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return [(key, f"{label}, now: (empty)")]
    rows: list[tuple[str, str]] = []
    left = budget
    lines = text.split("\n")
    for n, raw in enumerate(lines, start=1):
        line = one_line(raw).replace("«", "").replace("»", "")
        if len(line) > left:
            rest = len(line) - left + sum(len(x) for x in lines[n:])
            if left > 0:
                rows.append((key, f"{label}, now line {n} (start): «{line[:left]}»"))
            rows.append((key, f"{label}, now: this card does not show the last {rest} "
                              "characters of the old text. The save removes them too."))
            return rows
        rows.append((key, f"{label}, now line {n}: «{line}»"))
        left -= len(line)
    return rows


def _new_text(label: str, key: str, new: str) -> list[tuple[str, str]]:
    """The rows of a new text, line by line and whole."""
    if not new:
        return [(key, f"{label}, new: (empty)")]
    return [(key, f"{label}, new line {n}: «{line}»")
            for n, line in enumerate(new.split("\n"), start=1)]


def _list_rows(label: str, key: str, now: list[str], after: list[str]) -> list[tuple[str, str]]:
    """The rows of a list that a PUT replaces whole: each row now, each row
    after, and the rows that the save removes."""
    rows = [(f"{key}_now", f"{label} now ({len(now)}):")]
    rows += [(f"{key}_now", f"- now {n}: {line}") for n, line in enumerate(now, 1)]
    rows.append((f"{key}_after", f"{label} after the save ({len(after)}):"))
    rows += [(f"{key}_after", f"- after {n}: {line}") for n, line in enumerate(after, 1)]
    gone = list((Counter(now) - Counter(after)).elements())
    if gone:
        rows.append((f"{key}_gone", f"This save removes {len(gone)} of the rows now: "
                                    + "; ".join(gone)))
    return rows


# ── PATCH /notes/meetings/{id} ──────────────────────────────────────────────

_PATCH_FIELDS = ("title", "template_key", "scheduled_at", "copilot_enabled")


def _when(field: str, raw: Any) -> datetime:
    try:
        when = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
    except ValueError:
        when = None
    if when is None or when.tzinfo is None:
        raise nw._Refused(nw._BAD.format(
            field=field, why="Send a date and time with its offset, as "
                             "2026-12-01T15:00:00+05:30."))
    return when


def _same_when(old: Any, new: datetime) -> bool:
    if not old:
        return False
    try:
        return datetime.fromisoformat(str(old).replace("Z", "+00:00")) == new
    except ValueError:
        return False


async def _template_keys() -> set[str]:
    data = await _call("GET", "/notes/templates")
    if not isinstance(data, list):
        raise nw._Refused(nw._SHAPE)
    return {str(t["key"]) for t in data if isinstance(t, dict) and t.get("key")}


@annotate(read_only=False, idempotent=True, open_world=False)
async def notes_update_meeting(
    meeting_id: str, title: str | None = None, template_key: str | None = None,
    scheduled_at: str | None = None, copilot_enabled: bool | None = None,
) -> dict[str, Any]:
    """Change the title, the template, the planned time or the copilot switch of one of your meetings after one card. Send only the fields to change: every other one stays. No field can be cleared. scheduled_at is a date and time with its offset. template_key is a key that notes_templates shows."""
    try:
        nw._headers()
        mid = _mid(meeting_id)
        wanted: dict[str, Any] = {}
        if title is not None:
            wanted["title"] = nw._clean("title", title, MAX_TITLE)
            if not wanted["title"]:
                raise nw._Refused(nw._BAD.format(field="title", why="Send a title."))
        if template_key is not None:
            wanted["template_key"] = str(template_key).strip()
        if scheduled_at is not None:
            wanted["scheduled_at"] = _when("scheduled_at", scheduled_at)
        if copilot_enabled is not None:
            if not isinstance(copilot_enabled, bool):
                raise nw._Refused(nw._BAD.format(field="copilot_enabled",
                                                 why="Send true or false."))
            wanted["copilot_enabled"] = copilot_enabled
        if not wanted:
            raise nw._Refused("Name at least one field to change. Nothing was saved.")
        if "template_key" in wanted and wanted["template_key"] not in await _template_keys():
            raise nw._Refused(nw._BAD.format(
                field="template_key", why="Send a template key that notes_templates shows."))
        stored = await _meeting(mid)
        changes = {f: v for f, v in wanted.items()
                   if not (_same_when(stored.get(f), v) if f == "scheduled_at"
                           else stored.get(f) == v)}
        if not changes:
            return {"ok": True, "saved": [], "meeting_id": mid, "note": _SAME}
        rows = [("meeting", f"Meeting: {_shown(stored.get('title'))}")]
        for field, value in changes.items():
            new = (value.isoformat() if isinstance(value, datetime)
                   else ("on" if value else "off") if isinstance(value, bool) else value)
            old = stored.get(field)
            old_shown = ("(the account default)" if field == "copilot_enabled" and old is None
                         else ("on" if old else "off") if isinstance(old, bool)
                         else _shown(old))
            rows.append((field, f"{field}: {old_shown} to «{new}»"))
        note = [_whose(stored)]
        if changes.get("copilot_enabled") is True:
            note.append("With the copilot on, it starts when this meeting goes live and "
                        "makes AI suggestions in the call. With live transcription on auto, "
                        "that costs money for each minute.")
        if "template_key" in changes:
            note.append("The next notes of this meeting use the new template.")
        note.append("Each other field stays as it is. " + _APPROVE)
        await _ask("Change this meeting?", f"Fields: {', '.join(changes)}",
                   " ".join(note), rows)
        again = await _meeting(mid)
        if any(again.get(f) != stored.get(f) for f in _PATCH_FIELDS):
            raise nw._Refused(nw._MOVED.format(what="meeting"), decision="approved")
        body = {f: (v.isoformat() if isinstance(v, datetime) else v)
                for f, v in changes.items()}
        await _call("PATCH", reads._meeting_path("/notes/meetings/{}", mid), body,
                    act="change of the meeting")
    except nw._Refused as exc:
        return exc.result
    return nw._done("The meeting is saved.", saved=sorted(changes), meeting_id=mid)


# ── The texts: note, scratch notes, brief ───────────────────────────────────


async def _note(mid: str) -> dict[str, Any]:
    data = await _call("GET", reads._meeting_path("/notes/meetings/{}/note", mid))
    if not isinstance(data, dict):
        raise nw._Refused(nw._SHAPE)
    return data


@annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def notes_set_meeting_note(meeting_id: str, notes_md: str) -> dict[str, Any]:
    """Replace the whole edited note of one of your meetings after one card. Send the whole new text, of at most 2400 characters. A text of many short lines may not fit on the card, and the tool then says so. "" clears it. Never replace a note that you did not read whole: read notes_meeting_note first when you add to it."""
    try:
        nw._headers()
        mid = _mid(meeting_id)
        text = nw._clean("notes_md", notes_md, MAX_NOTE, lines=True)
        stored = await _note(mid)
        now = stored.get("notes_md")
        if stored.get("updated_at") and text == (now or ""):
            return {"ok": True, "saved": [], "meeting_id": mid, "note": _SAME}
        meeting = await _meeting(mid)
        note = [_whose(meeting), "The new text replaces the whole old text."]
        if not stored.get("updated_at"):
            note.append("This meeting has no edited note yet, so the page shows the AI "
                        "summary. After the save the page shows this text in its place.")
        if stored.get("notes_json"):
            note.append("The save also clears the structured copy of the AI notes, as a "
                        "save in the Notes app does.")
        note += [_DATA_NOTE, _APPROVE]
        new_rows = _new_text("Note", "note_new", text)
        body = " ".join(note)
        await _ask(
            "Replace the note of this meeting?" if text else "Clear the note of this meeting?",
            f"{len(text)} characters in place of {len(now or '')}", body,
            _old_text("Note", "note_now", now, _old_budget(body, new_rows)) + new_rows)
        again = await _note(mid)
        if (again.get("notes_md"), again.get("updated_at")) != (now, stored.get("updated_at")):
            raise nw._Refused(nw._MOVED.format(what="meeting note"), decision="approved")
        await _call("PUT", reads._meeting_path("/notes/meetings/{}/note", mid),
                    {"notes_md": text}, act="note")
    except nw._Refused as exc:
        return exc.result
    return nw._done("The note is saved." if text else "The note is cleared.",
                    saved=["notes_md"], meeting_id=mid)


async def _set_text(meeting_id: Any, raw: Any, *, field: str, column: str, limit: int,
                    template: str, label: str, what: str, effect: str) -> dict[str, Any]:
    """The idiom of a meeting text that a PUT replaces whole: the scratch notes
    and the brief. The old text is ``column`` of the meeting detail."""
    try:
        nw._headers()
        mid = _mid(meeting_id)
        text = nw._clean(field, raw, limit, lines=True)
        stored = await _meeting(mid)
        now = stored.get(column)
        if text == (now or ""):
            return {"ok": True, "saved": [], "meeting_id": mid, "note": _SAME}
        key = "brief" if field == "brief" else "scratch"
        body = " ".join([_whose(stored), "The new text replaces the whole old text.", effect,
                         _DATA_NOTE, _APPROVE])
        head = [("meeting", f"Meeting: {_shown(stored.get('title'))}")]
        new_rows = _new_text(label, f"{key}_new", text)
        await _ask(
            f"Replace the {what} of this meeting?" if text else f"Clear the {what} of this meeting?",
            f"{len(text)} characters in place of {len(now or '')}", body,
            [*head, *_old_text(label, f"{key}_now", now, _old_budget(body, head + new_rows)),
             *new_rows])
        if (await _meeting(mid)).get(column) != now:
            raise nw._Refused(nw._MOVED.format(what=what), decision="approved")
        await _call("PUT", reads._meeting_path(template, mid), {field: text}, act=what)
    except nw._Refused as exc:
        return exc.result
    return nw._done(f"The {what} is saved." if text else f"The {what} is cleared.",
                    saved=[field], meeting_id=mid)


@annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def notes_set_meeting_scratch(meeting_id: str, scratch_notes: str) -> dict[str, Any]:
    """Replace your whole rough notes of one of your meetings after one card. The next AI notes treat them as the points to stress. Send the whole new text, of at most 2400 characters. "" clears them. Never replace text that you did not read whole: notes_meeting shows the rough notes."""
    return await _set_text(
        meeting_id, scratch_notes, field="scratch_notes", column="scratch_notes",
        limit=MAX_SCRATCH, template="/notes/meetings/{}/scratch", label="Rough notes",
        what="rough notes",
        effect="The next AI notes of this meeting treat these as the points to stress.")


@annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def notes_set_meeting_brief(meeting_id: str, brief: str) -> dict[str, Any]:
    """Replace the whole copilot brief of one of your meetings after one card: what the meeting is for. Send the whole new text, of at most 1200 characters. "" clears it. Never replace a brief that you did not read: notes_meeting shows it."""
    return await _set_text(
        meeting_id, brief, field="brief", column="copilot_brief", limit=MAX_BRIEF,
        template="/notes/meetings/{}/brief", label="Brief", what="brief",
        effect="The copilot of this meeting reads the brief from its next suggestion.")


# ── The agenda ──────────────────────────────────────────────────────────────


def _agenda_title(n: int, raw: Any) -> str:
    title = nw._clean(f"agenda[{n}].title", raw if isinstance(raw, str) else "", MAX_AGENDA_TITLE)
    # The route strips one bullet. Strip each one, so the route keeps the title.
    while True:
        bare = _BULLET.sub("", title, count=1).strip()
        if bare == title:
            break
        title = bare
    if not title:
        raise nw._Refused(nw._BAD.format(field=f"agenda[{n}].title", why="Send a title."))
    return title


def _agenda_items(items: Any) -> list[dict[str, str]]:
    if not isinstance(items, list):
        raise nw._Refused(nw._BAD.format(field="items", why="Send a list of items."))
    if len(items) > MAX_AGENDA_ITEMS:
        raise nw._Refused(nw._BAD.format(
            field="items", why=f"Send at most {MAX_AGENDA_ITEMS} items."))
    out: list[dict[str, str]] = []
    for n, raw in enumerate(items, start=1):
        if isinstance(raw, str):
            raw = {"title": raw}
        if not isinstance(raw, dict):
            raise nw._Refused(nw._BAD.format(field=f"agenda[{n}]",
                                             why="Send {title, notes}."))
        out.append({"title": _agenda_title(n, raw.get("title")),
                    "notes": nw._clean(f"agenda[{n}].notes", raw.get("notes") or "",
                                       MAX_AGENDA_NOTES)})
    return out


def _agenda_line(item: dict[str, Any]) -> str:
    line = _shown(item.get("title"))
    if item.get("notes"):
        line += f", with the words {_shown(item['notes'])}"
    return line


async def _agenda(mid: str) -> list[dict[str, Any]]:
    data = await _call("GET", reads._meeting_path("/notes/meetings/{}/agenda", mid))
    agenda = data.get("agenda") if isinstance(data, dict) else None
    if not isinstance(agenda, list):
        raise nw._Refused(nw._SHAPE)
    return [{"title": str(r.get("title") or ""), "notes": str(r.get("notes") or "")}
            for r in agenda if isinstance(r, dict)]


@annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def notes_set_meeting_agenda(meeting_id: str, items: list[Any]) -> dict[str, Any]:
    """Replace the whole agenda of one of your meetings after one card. Send each item in order, as {title, notes}, at most 12. An item left out is removed. Read notes_meeting_agenda first when you add to it."""
    try:
        nw._headers()
        mid = _mid(meeting_id)
        after = _agenda_items(items)
        now = await _agenda(mid)
        if after == now:
            return {"ok": True, "saved": [], "meeting_id": mid, "note": _SAME}
        meeting = await _meeting(mid)
        await _ask(
            "Replace the agenda of this meeting?",
            f"{len(now)} items now, {len(after)} after. The new list replaces the whole list.",
            " ".join([_whose(meeting), "The live copilot measures the talk against this agenda.",
                      _DATA_NOTE, _APPROVE]),
            _list_rows("Agenda", "agenda", [_agenda_line(i) for i in now],
                       [_agenda_line(i) for i in after]))
        if await _agenda(mid) != now:
            raise nw._Refused(nw._MOVED.format(what="agenda"), decision="approved")
        await _call("PUT", reads._meeting_path("/notes/meetings/{}/agenda", mid),
                    {"agenda": after}, act="agenda")
    except nw._Refused as exc:
        return exc.result
    return nw._done("The agenda is saved.", saved=["agenda"], meeting_id=mid, count=len(after))


# ── The attendees ───────────────────────────────────────────────────────────


def _attendee_rows(attendees: Any) -> list[dict[str, str]]:
    if not isinstance(attendees, list):
        raise nw._Refused(nw._BAD.format(field="attendees", why="Send a list."))
    if len(attendees) > MAX_ATTENDEES:
        raise nw._Refused(nw._BAD.format(
            field="attendees", why=f"Send at most {MAX_ATTENDEES} attendees."))
    out: list[dict[str, str]] = []
    for n, raw in enumerate(attendees, start=1):
        if not isinstance(raw, dict):
            raise nw._Refused(nw._BAD.format(field=f"attendees[{n}]",
                                             why="Send {name, email}."))
        name = nw._clean(f"attendees[{n}].name", raw.get("name") or "", MAX_NAME)
        email = nw._clean(f"attendees[{n}].email", raw.get("email") or "", MAX_EMAIL)
        if email and not _EMAIL.match(email):
            raise nw._Refused(nw._BAD.format(field=f"attendees[{n}].email",
                                             why="Send one email address."))
        if not (name or email):
            raise nw._Refused(nw._BAD.format(field=f"attendees[{n}]",
                                             why="Send a name or an email address."))
        out.append({"name": name, "email": email})
    return out


def _refuse_hidden_removal(now: list[dict[str, str]], after: list[dict[str, str]]) -> None:
    """Refuse a save that removes an attendee that ``notes_meeting`` does not
    show: the model could not have read it."""
    def key(row: dict[str, str]) -> tuple[str, str]:
        return row["name"], row["email"]
    removed = Counter(map(key, now)) - Counter(map(key, after))
    if any(key(row) in removed for row in now[reads.MAX_LIST_ITEMS:]):
        raise nw._Refused(_HIDDEN_ROWS.format(n=reads.MAX_LIST_ITEMS))


def _attendee_line(row: dict[str, Any]) -> str:
    return f"name {_shown(row.get('name'))}, address {_shown(row.get('email'))}"


def _stored_attendees(meeting: dict[str, Any]) -> list[dict[str, str]]:
    raw = meeting.get("attendees")
    if not isinstance(raw, list):
        raise nw._Refused(nw._SHAPE)
    return [{"name": str(a.get("name") or ""), "email": str(a.get("email") or "")}
            for a in raw if isinstance(a, dict)]


@annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def notes_set_meeting_attendees(meeting_id: str,
                                      attendees: list[dict[str, str]]) -> dict[str, Any]:
    """Replace the whole list of outside attendees of one of your meetings after one card. Send each attendee as {name, email}, at most 50. An attendee left out is removed. Never replace a list that you did not read whole: read notes_meeting first, and when it says that it shows the first 20 only, make the change in the Notes app."""
    try:
        nw._headers()
        mid = _mid(meeting_id)
        after = _attendee_rows(attendees)
        stored = await _meeting(mid)
        now = _stored_attendees(stored)
        if after == now:
            return {"ok": True, "saved": [], "meeting_id": mid, "note": _SAME}
        _refuse_hidden_removal(now, after)
        await _ask(
            "Replace the attendees of this meeting?",
            f"{len(now)} attendees now, {len(after)} after. The new list replaces the "
            "whole list.",
            " ".join([_whose(stored), "Notes sends the email of an action item only to an "
                      "address on this list or to you, when you approve the item. With "
                      "auto-dispatch of emails on, Notes only puts a draft in your "
                      "mailbox, and you send it. The copilot finds past meetings by these "
                      "addresses.", _LIST_NOTE, _APPROVE]),
            [("meeting", f"Meeting: {_shown(stored.get('title'))}"),
             *_list_rows("Attendees", "attendees", [_attendee_line(a) for a in now],
                         [_attendee_line(a) for a in after])])
        if _stored_attendees(await _meeting(mid)) != now:
            raise nw._Refused(nw._MOVED.format(what="attendees"), decision="approved")
        await _call("PUT", reads._meeting_path("/notes/meetings/{}/attendees", mid),
                    {"attendees": after}, act="attendee list")
    except nw._Refused as exc:
        return exc.result
    return nw._done("The attendees are saved.", saved=["attendees"], meeting_id=mid,
                    count=len(after))


# ── The speaker names ───────────────────────────────────────────────────────


def _speaker_map(meeting: dict[str, Any]) -> dict[str, str]:
    raw = meeting.get("speaker_names")
    if not isinstance(raw, dict):
        raise nw._Refused(nw._SHAPE)
    return {str(k): str(v) for k, v in raw.items()}


def _labels(meeting: dict[str, Any], names: dict[str, str]) -> set[str]:
    """The speaker labels of the transcript, and the labels that hold a name."""
    segs = meeting.get("segments") if isinstance(meeting.get("segments"), list) else []
    return {str(s["speaker_label"]) for s in segs
            if isinstance(s, dict) and s.get("speaker_label")} | set(names)


@annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def notes_name_meeting_speakers(meeting_id: str, names: dict[str, str]) -> dict[str, Any]:
    """Name the speakers of the transcript of one of your meetings after one card. Send {speaker label: name} for only the labels to change, as S1 in notes_meeting. "" removes the name of that label. Each other name stays."""
    try:
        nw._headers()
        mid = _mid(meeting_id)
        if not isinstance(names, dict) or not names:
            raise nw._Refused(nw._BAD.format(field="names",
                                             why="Send at least one {label: name}."))
        given = {nw._clean("label", k, MAX_LABEL): nw._clean(f"names.{k}", v, MAX_NAME)
                 for k, v in names.items()}
        if len(given) != len(names):
            raise nw._Refused(_TWO_LABELS)
        stored = await _meeting(mid)
        now = _speaker_map(stored)
        known = _labels(stored, now)
        unknown = sorted(k for k in given if k not in known)
        if unknown or "" in given:
            raise nw._Refused(nw._BAD.format(
                field="names", why="Send the speaker labels of this transcript, as "
                                   "notes_meeting shows them."))
        after = dict(now)
        for label, name in given.items():
            if name:
                after[label] = name
            else:
                after.pop(label, None)
        changed = sorted(k for k in given if now.get(k) != after.get(k))
        if not changed:
            return {"ok": True, "saved": [], "meeting_id": mid, "note": _SAME}
        rows = [("meeting", f"Meeting: {_shown(stored.get('title'))}")]
        rows += [(f"speaker_{k}", f"Speaker {k}: {_shown(now.get(k))} to "
                                  f"{_shown(after.get(k))}") for k in changed]
        kept = len(after) - sum(1 for k in changed if k in after)
        await _ask(
            "Name the speakers of this meeting?", f"{len(changed)} labels",
            " ".join([_whose(stored), f"The {kept} other names stay as they are. The notes, "
                      "the action owners and the follow-up email use these names. The "
                      "transcript labels do not change.", _DATA_NOTE, _APPROVE]), rows)
        if _speaker_map(await _meeting(mid)) != now:
            raise nw._Refused(nw._MOVED.format(what="speaker names"), decision="approved")
        await _call("PUT", reads._meeting_path("/notes/meetings/{}/speakers", mid),
                    {"names": after}, act="speaker names")
    except nw._Refused as exc:
        return exc.result
    return nw._done("The speaker names are saved.", saved=changed, meeting_id=mid)


#: The meeting writes of the ``notes`` pack, in the order of its skill family.
NOTES_MEETING_WRITE_TOOLS = (
    notes_update_meeting, notes_set_meeting_note, notes_set_meeting_scratch,
    notes_set_meeting_brief, notes_set_meeting_agenda, notes_set_meeting_attendees,
    notes_name_meeting_speakers,
)
