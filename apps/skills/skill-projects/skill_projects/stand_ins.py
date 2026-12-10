"""Who answers for the member: the three chat tools of the stand-in record (SW-121c).

Spec: ``project-docs/specs/agent_coordination.md`` §5.13.8, "The chat
surface (SW-121c)". Owner answers Q24 (``3ee46df4``) and Q24a to Q24h
(``8e5baab5``). D249 of ``work_plan.md`` §3.

A stand-in is an admin whom the member lets answer the agent questions that
are addressed to the member. The record lives in ``pm_answer_stand_ins``,
and ``gateway/routes/projects/answer_stand_ins.py`` is its one writer.

* ``answer_stand_ins`` (class A) lists ``mine`` and ``for_others``.
* ``add_answer_stand_in`` (class C) names one admin and an optional end
  date. It sends ``via`` ``chat``.
* ``remove_answer_stand_in`` (class C) ends one record of the member.

The two writes are class C because a stand-in is a grant: it gives an admin
the right to answer for the member. D169 (items 3 and 10) keeps a change of
access off a held chat, as it keeps ``grant_access`` and ``revoke_access``.
So neither write is on ``egress.HELD_CARD_WRITE_TOOLS``, and a chat that
read outside mail does not hold them (``egress.is_held_off_write``).

The rules:

* **The routes decide.** Each tool calls the routes as the member, through
  :mod:`skill_projects.client`. No tool holds a copy of a rule: who may be a
  stand-in, the cap and who may end a record are the route's.
* **The member only.** No tool takes a giver. The session of the member
  names the giver at the route (R5).
* **One card for each write**, through :func:`writes._confirm`, the one card
  door. The card leads with its impact, as each class C card does. Each call
  before the card is a read. Nothing is written before Approve. A list in
  the one-row argument is refused before any read.
* **The member's day.** Each date that a tool shows is the day in the
  member's saved zone, or in UTC with no saved zone.
* **No person, no write.** A run with no person present refuses both writes
  before any read (``acb_common.no_person``).
* **The flag.** With ``AGENT_ANSWER_STAND_INS_ORGS`` off, each route answers
  404. A tool then says that the feature is not on, and writes nothing.
* **Not on the MCP edge (Q24f).** The rows of the route manifest name no
  door op, and ``test_mcp_edge_coverage.py`` keeps the routes off the edge.

Fence: ``tests/unit/test_answer_stand_in_tools.py`` and the R8 case in
``tests/unit/test_answer_stand_ins_r8.py``.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from acb_common.no_person import NO_PERSON_TEXT, no_person_present
from acb_common.paging import paged

from skill_projects import client
from skill_projects.client import GatewayRefusal, data, delete, get, post, uuid_of
from skill_projects.guarded import ONE_ACT, _guard_card, _many
from skill_projects.reads import member_zone
from skill_projects.refusals import REFUSED
from skill_projects.writes import _confirm, _not_confirmed

try:
    from acb_skills.tool_annotations import annotate as _annotate
except Exception:  # pragma: no cover — platform package absent in isolation

    def _annotate(**_hints):  # type: ignore[misc]
        def _wrap(fn):
            return fn

        return _wrap


#: The list route, and the route of the candidates for the picker.
LIST_PATH = "/projects/answer-stand-ins"
CANDIDATES_PATH = "/projects/answer-stand-ins/candidates"

#: What the member reads when the flag is off (each route answers 404).
STAND_INS_OFF = "Letting an admin answer for you is not on for this organization."

#: The most names that one refusal lists.
_LIST_MAX = 8


def effect_line(name: str) -> str:
    """The effect line of the add card (spec §5.13.8, "The confirmation")."""
    return f"{name} can then answer agent questions that are addressed to you."


def _off(wrote: bool) -> str:
    return f"{STAND_INS_OFF} Nothing was changed." if wrote else STAND_INS_OFF


def _who(row: dict[str, Any], key: str) -> str:
    """The fenced name and address of the person in *key* of a record."""
    email = str(row.get(key) or "")
    name = str(row.get("display_name") or "").strip()
    return f"{data(name)} ({data(email)})" if name and name != email else data(email)


async def _member_tz() -> Any:
    """The member's saved zone, or UTC when no zone is saved, as
    :func:`_end_of` reads it."""
    zone = await member_zone()
    return ZoneInfo(zone) if zone else UTC


def _day(iso: Any, tz: Any = UTC) -> str:
    """The day of the ISO time *iso* in the zone *tz*, or ``""``. The route
    sends a time with a zone. A time with no zone reads as UTC."""
    try:
        at = datetime.fromisoformat(str(iso or ""))
    except ValueError:
        return ""
    if at.tzinfo is None:
        at = at.replace(tzinfo=UTC)
    return at.astimezone(tz).date().isoformat()


async def _read_list() -> dict[str, Any] | None:
    """The member's records, or ``None`` when the flag is off (404)."""
    try:
        got = await get(LIST_PATH)
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return None
        raise
    return got if isinstance(got, dict) else {"mine": [], "for_others": []}


@_annotate(read_only=True, destructive=False, idempotent=True, open_world=False)
async def answer_stand_ins(candidates: bool = False) -> str:
    """List who answers for the member, and for whom the member answers. A
    stand-in is an admin whom the member lets answer the agent questions that
    are addressed to the member. "They answer for you" lists the member's own
    records. "You answer for" lists the records that name the member. Each row
    has its record_id, for remove_answer_stand_in. With candidates true, it
    also lists the admins who can be a stand-in. Reads only."""
    got = await _read_list()
    if got is None:
        return _off(False)
    tz = await _member_tz() if (got.get("mine") or got.get("for_others")) else UTC
    lines = _record_lines(got, tz)
    if candidates:
        found = (await get(CANDIDATES_PATH)) or {}
        rows = [r for r in found.get("rows") or [] if isinstance(r, dict) and r.get("email")]
        lines.append(f"Admins who can answer for you ({len(rows)}):")
        lines += [f"- {data(r.get('display_name'))} ({data(r.get('email'))})" for r in rows]
        if not rows:
            lines.append("  No other owner or admin is active in your organization.")
    return "\n".join(lines)


def _record_lines(got: dict[str, Any], tz: Any = UTC) -> list[str]:
    """The two lists of the member's records, one row each. Each date is the
    day in the zone *tz*."""
    mine = [r for r in got.get("mine") or [] if isinstance(r, dict)]
    theirs = [r for r in got.get("for_others") or [] if isinstance(r, dict)]
    lines = [f"They answer for you ({len(mine)}):"]
    if not mine:
        lines.append("  Only you can answer the questions that agents address to you.")
    for r in mine:
        until = _day(r.get("expires_at"), tz)
        row = (
            f"- {_who(r, 'stand_in')} · since {_day(r.get('created_at'), tz) or '?'}"
            f" · {('until ' + until) if until else 'no end date'}"
        )
        if r.get("holds_role") is False:
            row += " · No longer an admin. They cannot answer."
        lines += [row, f"  record_id: {r.get('id')}"]
    lines.append(f"You answer for ({len(theirs)}):")
    if not theirs:
        lines.append("  Nobody lets you answer for them.")
    for r in theirs:
        until = _day(r.get("expires_at"), tz)
        lines += [
            f"- {_who(r, 'giver')} · since {_day(r.get('created_at'), tz) or '?'}"
            f" · {('until ' + until) if until else 'no end date'}",
            f"  record_id: {r.get('id')}",
        ]
    return lines


def _listed(rows: list[dict[str, Any]]) -> str:
    """The names in a refusal: the first page, the total, and where the rest
    is. ``answer_stand_ins`` with ``candidates`` lists each admin, so no
    name is out of reach."""
    page = paged(rows, 0, 0, default=_LIST_MAX, maximum=_LIST_MAX, noun="admins")
    shown = [f"{data(r.get('display_name'))} ({data(r.get('email'))})" for r in page.items]
    if not shown:
        return "(none)"
    more = (f", and {page.total - len(shown)} more of {page.total}. answer_stand_ins "
            "with candidates true lists each one" if page.line else "")
    return ", ".join(shown) + more


def _one_candidate(rows: list[dict[str, Any]], wanted: str) -> dict[str, Any] | str:
    """The one candidate that *wanted* names, or a sentence that refuses.

    An address matches only itself. A name matches each candidate with that
    exact name, case-insensitive. Two matches, or only close matches, are a
    question for the member, never a guess."""
    raw = " ".join(str(wanted or "").split())
    key = raw.casefold()
    if not key:
        return "add_answer_stand_in needs the name or the email of one admin. Nothing was changed."
    if "@" in key:
        same = [r for r in rows if str(r.get("email") or "").casefold() == key]
    else:
        same = [r for r in rows if str(r.get("display_name") or "").strip().casefold() == key]
    if len(same) == 1:
        return same[0]
    if len(same) > 1:
        return (
            f"{REFUSED} {data(raw)} names more than one admin: {_listed(same)}. "
            "Ask the member which one, and pass the email. Nothing was changed."
        )
    close = [r for r in rows if key in str(r.get("display_name") or "").casefold()
             or key in str(r.get("email") or "").casefold()]
    if close:
        return (
            f"{REFUSED} No admin is called exactly {data(raw)}. Close matches: "
            f"{_listed(close)}. Ask the member which one, and pass the email. "
            "Nothing was changed."
        )
    return (
        f"{REFUSED} {data(raw)} is not an admin who can answer for you. A stand-in "
        f"must be another active owner or admin of your organization. The admins "
        f"are: {_listed(rows)}. Nothing was changed."
    )


async def _end_of(day: str) -> tuple[str, str] | str:
    """``(expires_at, label)`` for the end of *day* in the member's zone, or
    a sentence that refuses. With no saved zone, the day ends in UTC, and
    the card says so."""
    try:
        picked = date.fromisoformat(str(day).strip())
    except ValueError:
        return f"until must be a date, YYYY-MM-DD. Got {data(day)}. Nothing was changed."
    zone = await member_zone()
    tz = ZoneInfo(zone) if zone else UTC
    at = datetime.combine(picked, time(23, 59, 59), tzinfo=tz)
    if at <= datetime.now(UTC):
        return f"until must be today or a later day. Got {picked.isoformat()}. Nothing was changed."
    return at.isoformat(), f"{picked.isoformat()}, end of the day ({zone or 'UTC'})"


def _route_refusal(exc: GatewayRefusal, wrote: bool = True) -> str:
    """One plain sentence for a refused write. A 422 ``stand_in_refused``
    and a 409 ``stand_in_cap`` give the route's own message."""
    status = getattr(exc, "status", None)
    said = str(getattr(exc, "detail", "") or "").strip()
    if status == 404 and said.lower() in ("", "not found"):
        return _off(wrote)
    if status in (409, 422) and said:
        return f"{REFUSED} {said} Nothing was changed."
    if status == 403:
        return f"{REFUSED} Only a person names who answers for them. Nothing was changed."
    raise exc


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def add_answer_stand_in(stand_in: str, until: str = "") -> str:
    """Let ONE admin answer the agent questions that are addressed to the
    member. stand_in is the name or the email of the admin. Only another
    active owner or admin of the organization can be a stand-in. until is an
    optional last day, YYYY-MM-DD, in the member's zone. With no until, the
    record has no end date. One card names the member, the admin, the end
    date and the effect, and nothing is written before the member approves.
    A run that no person watches cannot do this, and a chat that read outside
    mail does not hold this tool. remove_answer_stand_in undoes it."""
    if no_person_present():
        return f"{REFUSED} {NO_PERSON_TEXT} Nothing was changed."
    if _many(stand_in):
        return f"add_answer_stand_in {ONE_ACT.replace('id', 'admin')}"
    got = await _read_list()
    if got is None:
        return _off(True)
    try:
        found = await get(CANDIDATES_PATH)
    except GatewayRefusal as exc:
        return _route_refusal(exc)
    rows = [r for r in (found or {}).get("rows") or [] if isinstance(r, dict) and r.get("email")]
    one = _one_candidate(rows, stand_in)
    if isinstance(one, str):
        return one
    email = str(one.get("email")).strip().lower()
    name = data(one.get("display_name") or email)
    held = next((r for r in got.get("mine") or []
                 if isinstance(r, dict) and str(r.get("stand_in") or "").lower() == email), None)
    if held is not None:
        return (f"{name} already answers for you. Nothing was changed.\n"
                f"  record_id: {held.get('id')}")
    body: dict[str, Any] = {"stand_in": email, "via": "chat"}
    end = "No end date"
    if str(until or "").strip():
        ends = await _end_of(until)
        if isinstance(ends, str):
            return ends
        body["expires_at"], end = ends
    me = client.current_user_email()
    card = {"giver": f"{data(me)} (you)" if me else "you",
            "stand_in": f"{name} ({data(email)})", "ends": end}
    if not await _confirm(
        title="Let an admin answer for you?",
        detail=f"{name} · {end}",
        context=_guard_card(
            f"1 stand-in record. {effect_line(name)} Each answer shows both names.", card),
    ):
        return _not_confirmed()
    try:
        made = await post(LIST_PATH, body)
    except GatewayRefusal as exc:
        return _route_refusal(exc)
    rid = str((made or {}).get("id") or "")
    return f"{name} can now answer agent questions addressed to you. {end}.\n  record_id: {rid}"


def _pick_record(got: dict[str, Any], record_id: str, person: str) -> tuple[dict[str, Any], bool] | str:
    """``(record, mine)`` for the record that the member names, or a
    sentence that refuses. *mine* is true for a record that the member gave."""
    rows = [(r, True) for r in got.get("mine") or [] if isinstance(r, dict)]
    rows += [(r, False) for r in got.get("for_others") or [] if isinstance(r, dict)]
    if record_id:
        rid = uuid_of(record_id, "stand_in record_id")
        found = [(r, mine) for r, mine in rows if str(r.get("id") or "").lower() == rid]
    else:
        key = " ".join(str(person or "").split()).casefold()
        if not key:
            return ("remove_answer_stand_in needs a record_id or a person. "
                    "answer_stand_ins lists them. Nothing was changed.")

        def other(r: dict[str, Any], mine: bool) -> tuple[str, str]:
            return (str(r.get("stand_in" if mine else "giver") or "").casefold(),
                    str(r.get("display_name") or "").strip().casefold())

        found = [(r, mine) for r, mine in rows if key in other(r, mine)]
    if len(found) == 1:
        return found[0]
    if not found:
        return (f"{REFUSED} No active record of yours matches. answer_stand_ins lists "
                "them. Nothing was changed.")
    return (f"{REFUSED} More than one record matches. Pass the record_id from "
            "answer_stand_ins. Nothing was changed.")


@_annotate(read_only=False, destructive=True, idempotent=True, open_world=False)
async def remove_answer_stand_in(record_id: str = "", person: str = "") -> str:
    """End ONE stand-in record of the member. Pass the record_id from
    answer_stand_ins, or person: the name or the email of the other person
    of the record. That is the admin who answers for the member, or the
    member for whom the member answers. One card names both people and the
    effect, and nothing is written before the member approves. A run that no
    person watches cannot do this, and a chat that read outside mail does not
    hold this tool. add_answer_stand_in gives a new record."""
    if no_person_present():
        return f"{REFUSED} {NO_PERSON_TEXT} Nothing was changed."
    if _many(record_id) or _many(person):
        return f"remove_answer_stand_in {ONE_ACT.replace('id', 'record_id or person')}"
    got = await _read_list()
    if got is None:
        return _off(True)
    picked = _pick_record(got, str(record_id or "").strip(), person)
    if isinstance(picked, str):
        return picked
    row, mine = picked
    rid = uuid_of(row.get("id"), "stand_in record_id")
    me = client.current_user_email()
    you = f"{data(me)} (you)" if me else "you"
    if mine:
        other = _who(row, "stand_in")
        card = {"giver": you, "stand_in": other}
        effect = f"{other} can then no longer answer agent questions that are addressed to you."
    else:
        other = _who(row, "giver")
        card = {"giver": other, "stand_in": you}
        effect = f"You can then no longer answer agent questions that are addressed to {other}."
    until = _day(row.get("expires_at"), await _member_tz()) if row.get("expires_at") else ""
    card["ends"] = until or "No end date"
    if not await _confirm(
        title="End this stand-in record?",
        detail=other,
        context=_guard_card(f"1 stand-in record ends. {effect}", card),
    ):
        return _not_confirmed()
    try:
        await delete(f"{LIST_PATH}/{rid}")
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 404:
            return (f"{REFUSED} The record is gone, or it is not yours. answer_stand_ins "
                    "lists them. Nothing was changed.")
        return _route_refusal(exc)
    return f"Ended. {effect}\n  record_id: {rid}"
