"""Class B tools — writes the app can undo. One card each, and a batch is one card.

Spec: ``project-docs/specs/projects_ai_chat.md`` §3.2 and §5.

**The shape is the CRM agent's** (``apps/agents/agent-crm/agents.py``,
WS-26d-write), copied rather than reinvented:

1. **Reads may precede the card. Writes may not.** A tool reads the row it is
   about to change so the card can NAME it — "update task 8f3c…" is a
   signature bought under a misdescription. Every call before the card is a
   ``GET``, and ``test_projects_agent_writes.py`` asserts that per tool.
2. **The card is** ``acb_skills.ask_tools.request_confirmation``, imported
   inside the tool the way the CRM and email agents do, so a test can stub
   it. It fails CLOSED: a run with nobody to answer writes nothing. No tool
   here passes ``non_interactive_default="approve"``, and a test asserts the
   absence in the source.
3. **Names where a person speaks names.** A status is resolved against the
   project's own vocabulary, every case-insensitive match, never the first.
   Two matches is a question for the member. A person may be given by name
   and is resolved through the picker the same way.
4. **The card shows the payload that goes on the wire**, budgeted under the
   4000-character clip with the fixed line first (the CRM's ``_fields_block``
   lesson).

What is deliberately NOT here: hard delete (D-PM-35) and the class C acts
(archive, merge, bulk, move a project, every delete — S3). ``manifest.py``
is the record.

S2b (2026-09-23) added the rest of class B: the vocabulary writes (a status,
a type, a field, a tag — create and update), editing the member's own
comment, the repeat rule, the private capture and the member's own overlay.
A vocabulary row is named by the member; the tool resolves it against the
project's own list the way a status is, every match and never the first.
"""

from __future__ import annotations

import asyncio
import calendar
import functools
import hashlib
import json
import math
import re
import weakref
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import httpx
from acb_common.card_body import (
    CARD_CLIP,
    CUT_MARK,
    CardWontFit,
    card_body,
    cut_refusal,
    is_cut,
)
from acb_common.mentions import mention_targets, new_mentions
from acb_common.plan_view_flag import plan_view_on

from skill_projects import choices, task_files
from skill_projects.client import (
    GatewayRefusal,
    PreconditionFailed,
    data,
    delete,
    get,
    patch,
    post,
    post_file,
    put,
    uuid_of,
)
from skill_projects.hues import hue_of
from skill_projects.milestone_report import PLAN_SECTIONS
from skill_projects.milestone_word import milestone_words, type_word
from skill_projects.priority import (
    CLEAR_PRIORITY,
    Removed,
    card_view,
    level_label,
    level_note,
    priority_fields,
    takes_priority,
)
from skill_projects.reads import (
    REMINDER_PAGE_MAX,
    REMINDERS,
    SNOOZE_MAX,
    SUBJECT_WORDS,
    UTC_NOTE,
    WEEKDAYS,
    _number,
    _rule_text,
    _task_line,
    _valid_zone,
    clock_of,
    for_the_model,
    is_root,
    no_card_channel,
    reminder_clock,
    reminders_off,
    resolve_at,
    saved_when,
    when_text,
)
from skill_projects.refusals import REFUSED, CardClosedByChat

try:
    from acb_skills.tool_annotations import annotate as _annotate
except Exception:  # pragma: no cover — platform package absent in isolation

    def _annotate(**_hints):  # type: ignore[misc]
        def _wrap(fn):
            return fn

        return _wrap


#: ``request_confirmation`` clips ``context`` at 4000 characters. The clip is
#: ours and visible, never the card silently losing whatever came last.
#: ``acb_common.card_body`` holds the rule: each short field shows, and only
#: long text may be cut.
CARD_CONTEXT_LIMIT = CARD_CLIP
_TRUNCATED = CUT_MARK
#: The fixed first line of every card body. The member signs as themselves.
CARD_NOTE = "This change is recorded as yours, made through the Projects assistant."
#: STL-7 (``one_assistant_context.md`` §11.5.5): the first line for an org on
#: ``SEAMLESS_TOOLS_ORGS``. It names no assistant.
CARD_NOTE_PLAIN = "This change is recorded as yours."


#: A line break inside a fenced card value (task 4894). A card is read line by
#: line, so a value never holds a real newline. The browser turns this mark
#: back into a break, for the values that it draws as Markdown.
CARD_LINE_BREAK = "\u241e"


def question_lines(text: Any, limit: int) -> str:
    """An agent's question for a card: fenced, at most *limit* characters, on
    one card line, with each of its line breaks kept as :data:`CARD_LINE_BREAK`."""
    plain = str(text or "").replace(CARD_LINE_BREAK, " ")
    joined = CARD_LINE_BREAK.join(" ".join(line.split()) for line in plain.splitlines())
    joined = re.sub(f"{CARD_LINE_BREAK}{{3,}}", CARD_LINE_BREAK * 2, joined)
    joined = joined.strip(CARD_LINE_BREAK)
    if len(joined) > limit:
        joined = f"{joined[: limit - 1].rstrip(CARD_LINE_BREAK)}\u2026"
    return data(joined)


def card_note() -> str:
    """The fixed first line of the card: :data:`CARD_NOTE_PLAIN` when
    ``SEAMLESS_TOOLS_ORGS`` names the bound tenant, else :data:`CARD_NOTE`
    with its bytes of today (STL-7).

    It calls ``acb_common.seamless_tools_flag.seamless_tools_on``, THE one
    reader of the flag, in the package below this skill, and not
    ``acb_skills``. The tenant is ``current_tenant()``, never request input
    (R5). No tenant, an org that the list does not name, and a fault each give
    :data:`CARD_NOTE`. Fence: ``tests/unit/test_projects_agent_writes.py``."""
    try:
        from acb_common.db import current_tenant
        from acb_common.seamless_tools_flag import seamless_tools_on

        on = seamless_tools_on(current_tenant())
    except Exception:  # the card of today after a fault
        return CARD_NOTE
    return CARD_NOTE_PLAIN if on else CARD_NOTE

#: How many rows one batch card may list before it refuses. A card nobody
#: reads is not consent.
MAX_BATCH = 50

LINK_TYPES = ("blocks", "relates_to", "duplicates")


# ── The card ─────────────────────────────────────────────────────────────────


def _fields_block(
    payload: dict[str, Any], *, before: dict[str, Any] | None = None, lead: str = "",
) -> str:
    """The payload as the card body, rendered from what goes on the wire.

    ``before`` adds the current value beside each changed field, so a member
    approving an update sees the change and not only the result. *lead* is a
    line that stays right under the fixed note. Each short field shows, and only
    long text may be cut (``acb_common.card_body``). A body whose short fields do
    not fit raises the refusal, in every chat.
    """
    first = card_note()
    note = f"{first}\n{lead}" if lead else first
    return card_body(note, _card_rows(payload, before=before))


def _fits_on_card(payload: dict[str, Any]) -> bool:
    """Does the whole payload fit under the clip, with no truncation?

    A tool whose card IS the list of what it creates refuses instead of
    cutting it (WS-27bm S7d, §13.6 rule 8). A cut card is not consent.
    """
    return len(_card_lines(payload)) <= CARD_CONTEXT_LIMIT - len(card_note()) - 1


def _card_lines(payload: dict[str, Any], *, before: dict[str, Any] | None = None) -> str:
    """The card body before the clip: one ``key: value`` line per field."""
    return "\n".join(line for _key, line in _card_rows(payload, before=before))


def _card_rows(
    payload: dict[str, Any], *, before: dict[str, Any] | None = None,
) -> list[tuple[str, str]]:
    """Each field of the card: its key, and its whole ``key: value`` line."""

    def shown(value: Any) -> Any:
        # A value that carries a fence is usually ours (`data()`, `_ref()`),
        # and fencing it again would strip the inner pair of `#7 «title»`.
        # A raw payload string may carry one too, so the newline collapse
        # runs regardless: a card is read line by line, and a value that
        # spans lines can forge one (S2b review).
        if isinstance(value, str):
            return " ".join(value.split()) if "«" in value else data(value)
        return value

    rows: list[tuple[str, str]] = []
    for key, value in payload.items():
        if before is not None and key in before and before[key] != value:
            rows.append((key, f"{key}: {shown(before[key])} → {shown(value)}"))
        else:
            rows.append((key, f"{key}: {shown(value)}"))
    return rows


#: The most characters of a name in the detail line of a card. ``ask_tools``
#: clips that line at 500, so a long title would hide what comes after it.
_DETAIL_NAME_MAX = 120


def _brief(name: Any) -> str:
    """*name*, fenced, short enough for the detail line. The card body shows
    it whole."""
    text = " ".join(str(name or "").split())
    return data(text if len(text) <= _DETAIL_NAME_MAX else f"{text[:_DETAIL_NAME_MAX - 1]}…")


async def _held_chat() -> bool:
    """True when this chat read outside mail, and the switch is on (RX-1).

    ``egress.chat_is_held`` is the reader, and it fails closed. With no platform
    package, no run can be checked, so this reads as held.
    """
    try:
        from acb_skills.egress import chat_is_held
    except ImportError:
        return True
    return await chat_is_held()


def _cut_refusal_words(body: object) -> str:
    """``cut_refusal`` in the words of the source of the chat's mark
    (LNK-OPEN-m2, ``egress.held_cut_refusal``). With no platform package, the
    email words of before."""
    try:
        from acb_skills.egress import held_cut_refusal
    except ImportError:
        return cut_refusal(body)
    return held_cut_refusal(body)


async def _held_param_refusal(tool: str, param: str) -> str:
    """The answer of *tool* to *param* in a held chat, or ``""`` (RX-1). The
    parameter is one of ``egress.HELD_REFUSED_PARAMS``."""
    if not await _held_chat():
        return ""
    from acb_skills.egress import held_param_refusal

    return held_param_refusal(tool, param)


async def _check_card(context: str) -> None:
    """Two refusals at the one door (RX-1). A body past the clip would lose its
    tail in ``ask_tools`` with no mark, so no chat sends one. A held chat refuses
    a cut card too, because a cut text is not consent there."""
    if len(context) > CARD_CONTEXT_LIMIT:
        raise CardWontFit(
            "This change does not fit on one card, so nothing was changed. Split "
            "the change, and call the tool once more."
        )
    if is_cut(context) and await _held_chat():
        raise GatewayRefusal(_cut_refusal_words(context))


async def _confirm(
    title: str, detail: str, context: str, rows: list[dict[str, Any]] | None = None,
    edit: dict[str, Any] | None = None, own: bool = False,
) -> Any:
    """One door for every card. Imported inside so a test can stub the gate.

    With ``own`` (FORGE-W4, ``agent_starts.py``), a plain card binds the run's
    own member (``responder``), so no other person in the chat can press it.
    A run with no member shows no card.

    With ``rows`` (WS-46 P13 one-card), the card draws one checkbox per row,
    and the answer is the ``frozenset`` of the ticked row ids: empty when the
    member did not approve. With no rows, the call is exactly as before.

    With ``edit`` (EAC-1, ``projects_ai_chat.md`` §32), the card draws the
    form of a new task (``acb_skills.task_card.create_task_form``). The card
    binds the run's own member (``responder``), so only that member's answer
    counts. The answer is ``True`` for a plain approve (the original values),
    a ``task_card.TaskEdit`` for edited values, or falsy. With no form, the
    call is exactly as before.

    Task 2494: a chat message of the member closes the card
    (``close_on_steer``). Then this raises :class:`CardClosedByChat` with the
    text of ``ask_tools.CLOSED_BY_YOUR_MESSAGE`` (HRD-7), so no line after the
    card runs and nothing is written. ``refusals.refusals_as_text`` gives that
    text to the model, which reads the member's message as a user turn and can
    show a new card. A card that did nothing else answers
    :func:`_not_confirmed`.
    """
    from acb_skills.ask_tools import (
        CLOSED_BY_YOUR_MESSAGE,
        card_outcome_text,
        is_revised,
        request_confirmation,
    )

    try:
        await _check_card(context)
    except BaseException:
        # HRD-22b item 5: a card that is refused before it goes out never takes
        # the facts that the tool bound for it, so they must not reach the
        # digest of the next card.
        _drop_card_facts()
        raise
    # `fenced`: every member value on these cards is in «marks» (`data()`),
    # so the client draws each one as a token and never shows the marks.
    if edit is not None and rows is None:
        from skill_projects.client import current_user_email

        answer = await request_confirmation(
            title=title, detail=detail, context=context, fenced=True, close_on_steer=True,
            edit=edit, responder=current_user_email() or None,
        )
    elif rows is None and own:
        from skill_projects.client import current_user_email

        member = current_user_email()
        if not member:
            _drop_card_facts()
            raise GatewayRefusal("No member asks for this, so no card can show.", fixable=False)
        answer = await request_confirmation(
            title=title, detail=detail, context=context, fenced=True, close_on_steer=True,
            responder=member,
        )
    elif rows is None:
        answer = await request_confirmation(
            title=title, detail=detail, context=context, fenced=True, close_on_steer=True
        )
    else:
        answer = await request_confirmation(
            title=title, detail=detail, context=context, rows=rows, fenced=True,
            close_on_steer=True,
        )
    if is_revised(answer):
        raise CardClosedByChat(card_outcome_text(CLOSED_BY_YOUR_MESSAGE))
    return answer


def _not_confirmed() -> str:
    """The answer of a tool whose card did nothing (HRD-7).

    The words come from the one table of card outcomes
    (``ask_tools.card_not_done_text``): declined, timed out, no card, or
    another member answered. Each says what happened and the next step, so a
    timeout never reads as the member's no.

    On WhatsApp, ``create_task``'s card is parked for the member's Confirm
    (``acb_skills.whatsapp_acts``, WS-47 WAC-4). Nothing was written, as with a
    decline, but the model must not tell the member that it was declined, so
    the WhatsApp line comes first. When another act of the run already waits,
    the second one says so (``whatsapp_acts.busy_line``, RSA-3 row E).
    """
    from acb_skills.ask_tools import card_not_done_text

    try:
        from acb_skills.whatsapp_acts import busy_line, parked_line
    except Exception:  # pragma: no cover — platform package absent in isolation
        return card_not_done_text()
    return parked_line() or busy_line() or card_not_done_text()


def _act_ran(when: bool = True) -> None:
    """The act of this call's card really ran (task 3595, PARK-LINE):
    ``acb_skills.ask_tools.act_ran``, when *when* is True. A tool calls it at
    its success site only, after the write landed in full, so the park line
    of the reply may name the act. With no platform package, it does nothing."""
    if not when:
        return
    try:
        from acb_skills.ask_tools import act_ran
    except ImportError:  # pragma: no cover — platform package absent in isolation
        return
    act_ran()


def _drop_card_facts() -> None:
    """Forget the facts bound for a card that was refused (HRD-22b item 5)."""
    try:
        from acb_skills.whatsapp_acts import drop_card_facts
    except Exception:  # pragma: no cover — platform package absent in isolation
        return
    drop_card_facts()


def _bind_card_facts(**facts: Any) -> None:
    """Bind ids that the next card does not show (WS-47 WAC-4).

    ``acb_skills.whatsapp_acts.card_facts``: a stored WhatsApp act matches at
    Confirm only when these ids match too. The facts also go into the text
    that a late approve (HRD-22) and a stored call (RESUME-2a) match on, so
    a replay of a card whose facts changed gets no grant. The card that the
    member sees never changes.
    """
    try:
        from acb_skills.whatsapp_acts import card_facts
    except Exception:  # pragma: no cover — platform package absent in isolation
        return
    card_facts(**facts)


# ── Naming the row, and resolving names ──────────────────────────────────────


async def _task(task_id: str) -> tuple[str, dict[str, Any]]:
    """``(canonical id, row)``. The id is the one every path below uses, so a
    server-supplied ``row["id"]`` never reaches a URL: the writes fence
    accepts a path segment bound from ``uuid_of``, ``_task`` or ``_node``."""
    tid = uuid_of(task_id, "task_id")
    return tid, await get(f"/projects/tasks/{tid}")


def _ref(task: dict[str, Any]) -> str:
    """``#7 «Fix the extruder»`` — how a card names a task."""
    number = task.get("task_number")
    return f"#{number} {data(task.get('title'))}" if number is not None else data(task.get("title"))


async def _statuses_of(project_id: str) -> list[dict[str, Any]]:
    pid = uuid_of(project_id, "project_id")
    return ((await get(f"/projects/nodes/{pid}/statuses")) or {}).get("rows") or []


def _matches_by_name(rows: list[dict[str, Any]], wanted: str) -> list[dict[str, Any]]:
    """EVERY case-insensitive match, never the first (WS-26d-write decision 3).

    The stored name wins over the word that a type shows (EM-5). So a type of
    the team with the name "Milestone" stays reachable beside the system type
    "Epic", which shows the same word."""
    target = str(wanted or "").strip().lower()
    if not target:
        return []
    named = [r for r in rows if str(r.get("name") or "").strip().lower() == target]
    return named or [r for r in rows if type_word(r).strip().lower() == target]


def _names(rows: list[dict[str, Any]]) -> str:
    """The rows' names, each fenced. A refusal prints these, and the receipt
    card reads a refusal line by line: an unfenced name with a newline and a
    ``status_id:`` in it would paint the refusal green (S2b review)."""
    found = [data(type_word(r)) for r in rows if str(r.get("name") or "").strip()]
    return ", ".join(found) if found else "(none are configured)"


def _one_named(
    rows: list[dict[str, Any]], wanted: str, what: str, plural: str = ""
) -> dict[str, Any]:
    """The one row a spoken name means, or a refusal that lists them all.

    Every case-insensitive match, never the first. Two matches is a question
    for the member, not a coin toss (WS-26d-write decision 3).
    """
    found = _matches_by_name(rows, wanted)
    if len(found) == 1:
        return found[0]
    many = plural or f"{what}s"
    if not found:
        raise GatewayRefusal(
            f"No {what} is called {data(wanted)} in that project. The {many} are: {_names(rows)}."
        )
    quoted = ", ".join(data(type_word(r)) for r in found)
    raise GatewayRefusal(
        f"{data(wanted)} matches more than one {what} ({quoted}). "
        "Ask the member which one they mean."
    )


async def _named(
    rows: list[dict[str, Any]], wanted: str, what: str, plural: str = ""
) -> dict[str, Any]:
    """:func:`_one_named`, and one typed question when no row matches exactly.

    Owner, 2026-10-09. A name with NO exact match asks the ``decide`` engine
    which close row it means (``choices.resolve_name``), in place of a
    main-model round. A sure answer resolves it, and the card shows the row.
    ``unsure``, a low confidence or a failure raises today's refusal, with
    the real names. Two rows that share the exact name stay a question for
    the member, because no model can tell them apart by name.
    """
    try:
        return _one_named(rows, wanted, what, plural)
    except GatewayRefusal:
        if _matches_by_name(rows, wanted):
            raise
        row = await choices.resolve_name(rows, wanted, what)
        if row is None:
            raise
        return row


async def _lanes_of_task(project_id: str, task_id: str) -> list[dict[str, Any]]:
    """The lanes a task can be in. The project read first, and the task's own
    lanes read when the project is not visible (Task 3865).

    A member who holds a task by assignment alone cannot see its project, so
    ``/nodes/{id}/statuses`` answers 404. ``/my/tasks/{id}/lanes`` is behind
    the task, and it returns the lanes with no counts and no names of the
    project. Only a 404 falls back, and a refusal of the task read raises the
    first refusal, so the member sees one answer.
    """
    try:
        return await _statuses_of(project_id)
    except GatewayRefusal as first:
        if first.status != 404 or not str(task_id or "").strip():
            raise
        tid = uuid_of(str(task_id), "task_id")
        try:
            return ((await get(f"/projects/my/tasks/{tid}/lanes")) or {}).get("rows") or []
        except GatewayRefusal:
            raise first from None


async def _resolve_status(
    project_id: str, status: str, task_id: str = "",
) -> dict[str, Any]:
    """The one status row a spoken name means, or a refusal that lists them.

    *task_id* names the task being changed. It lets an assignee who cannot see
    the project resolve the name through the task's own lanes.
    """
    rows = await _lanes_of_task(project_id, task_id) if task_id else await _statuses_of(project_id)
    return await _named(rows, status, "status", "statuses")


#: H-236: the refusal of an agent assignee in a run that may not send. Such a
#: run holds for member data of a sandboxed turn, or for mail that a stranger
#: wrote, so the text claims neither cause. D169 item 7: it names the act and
#: the reason, and it sends the member to no app and no new chat.
AGENT_ASSIGNEE_REFUSED = (
    "This chat cannot assign a task to an agent now. An assigned agent starts a "
    "run of its own, outside the controls that hold this chat. Assign a person "
    "here, and tell the member in one sentence why the agent is not assigned."
)


class AgentAssigneeRefused(GatewayRefusal):
    """H-236 refused an agent assignee. :func:`agent_assignee_refusal_as_text`
    turns it into the tool's own answer, so the model reads why."""


def agent_assignee_refusal_as_text(
    fn: Callable[..., Awaitable[str]],
) -> Callable[..., Awaitable[str]]:
    """A Projects tool that answers an H-236 refusal with its text.

    The refusal is raised deep in :func:`_resolve_assignee`. A raised error
    reaches the model as "Error: Function failed.", so the tools that can
    assign return :data:`AGENT_ASSIGNEE_REFUSED` instead (fix round 2).
    """

    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> str:
        try:
            return await fn(*args, **kwargs)
        except AgentAssigneeRefused as exc:
            return str(exc)

    return wrapper


def _refuse_agent_assignee(assignee: str) -> str:
    """*assignee*, unless it names an agent and this run may not send (H-236).

    Assigning ``agent:<name>`` starts that agent's run in the gateway
    (``routes/projects/agent_dispatch.py``), where this run's ``no_egress``
    does not reach. So a run that holds the flag refuses the agent before
    any write. The flag comes from the run binding
    (``acb_skills.egress.no_egress_for_this_run``, which fails closed),
    never from the request.
    """
    if not assignee.startswith("agent:"):
        return assignee
    try:
        from acb_skills.egress import no_egress_for_this_run
    except ImportError:  # no platform package: no run can be checked
        raise AgentAssigneeRefused(AGENT_ASSIGNEE_REFUSED) from None
    if no_egress_for_this_run():
        raise AgentAssigneeRefused(AGENT_ASSIGNEE_REFUSED)
    return assignee


async def _resolve_assignee(value: str, *, dispatch: bool = True, exact: bool = False) -> str:
    """An email or ``agent:<name>`` passes through. A person's name resolves
    through the picker, and only when exactly one person matches.

    With *dispatch* (an assignee to ADD), an agent is refused in a run that
    may not send (:func:`_refuse_agent_assignee`, H-236). A removal passes
    ``dispatch=False``, because taking an agent off a task starts nothing.
    With *exact* (a name that the member edited on a card, EAC-1), a name
    that no person has exactly is refused, and no ``decide`` call is made.
    """
    resolved = await _resolve_assignee_name(value, exact=exact)
    if not dispatch:
        return resolved
    # RX-1: a top-level run in a marked chat binds no `no_egress`.
    if resolved.startswith("agent:") and await _held_chat():
        raise AgentAssigneeRefused(AGENT_ASSIGNEE_REFUSED)
    return _refuse_agent_assignee(resolved)


#: One address: one ``@``, a local part and a domain, with no space, no second
#: ``@`` and no fence mark. It does not prove that the person exists: the card
#: warns about an unknown address (:func:`_unknown_addresses`).
_ADDRESS_SHAPE = re.compile(r"[^\s@«»,;<>()]+@[^\s@«»,;<>()]+")


async def _resolve_assignee_name(value: str, *, exact: bool = False) -> str:
    raw = str(value or "").strip()
    if not raw:
        raise GatewayRefusal("An assignee needs a value.")
    if raw.lower().startswith("agent:"):
        return raw.lower()
    if "@" in raw:
        # H-162 (task 487): an address passes through, but only in the shape of
        # one. A broken one ("anitha@", "a b@c.io", "a@b@c") would reach the
        # route as a bare string, so it is refused here, before any card.
        if not _ADDRESS_SHAPE.fullmatch(raw):
            raise GatewayRefusal(
                f"{data(raw)} is not a valid email address. Pass one address, like "
                "name@company.com, or the person's name."
            )
        return raw.lower()
    payload = await get("/projects/assignees", {"q": raw})
    people = (payload or {}).get("people") or []
    agents = (payload or {}).get("agents") or []
    # The picker matches name, email AND title by substring, so "ops" can
    # return one person whose title is "Ops Lead". Only an exact name match
    # resolves on its own. Anything looser is a list for the member to pick
    # from, never a silent pick.
    same = [p for p in people + agents if str(p.get("name") or "").strip().lower() == raw.lower()]
    if len(same) == 1:
        return str(same[0].get("assignee")).lower()
    found = same or (people + agents)
    if not found:
        raise GatewayRefusal(f"Nobody matches {data(raw)}. Use people_for to find them.")
    names = ", ".join(f"{data(p.get('name'))} ({data(p.get('assignee'))})" for p in found[:8])
    if len(same) > 1:
        raise GatewayRefusal(f"{data(raw)} matches more than one person: {names}. Ask which.")
    # Owner, 2026-10-09: close matches and no exact one. ONE typed question
    # picks the person the name means, by NAME only (no address leaves). An
    # `unsure` or a failure gives the refusal below. The card names the
    # person and the address before anything is written. EAC-1: a name that
    # the member edited AFTER the card gets no question, because no card
    # would show the pick.
    picked = None if exact else await choices.resolve_name(found, raw, "person")
    if picked is not None and str(picked.get("assignee") or "").strip():
        return str(picked.get("assignee")).lower()
    raise GatewayRefusal(
        f"No person is called exactly {data(raw)}. Close matches: {names}. "
        "Pass the address, or ask which one."
    )


async def _names_known(addresses: list[str]) -> set[str]:
    """The lower-case addresses of *addresses* that the people directory names.
    One exact lookup (`/people/names`), not the picker: the picker matches by
    substring and only among active people (S6 review)."""
    payload = (await get("/projects/people/names", {"emails": ",".join(addresses)})) or {}
    return {str(k).lower() for k in (payload.get("names") or {})}


async def _cannot_open(addresses: list[str]) -> list[str]:
    """The addresses of *addresses* (known to the directory) whose person cannot
    open a task given to them: not active, or no login (task 3636). One read of
    ``/people/reach``, none for an empty list. A failed read raises, so no card
    shows with a warning missing."""
    if not addresses:
        return []
    reach = (await get("/projects/people/reach", {"emails": ",".join(addresses)})) or {}
    listed = {str(a).lower() for a in reach.get("not_reachable") or []}
    return [a for a in addresses if a.lower() in listed]


async def _address_check(who: list[str]) -> tuple[list[str], list[str]]:
    """The addresses among ``who`` that the people directory does not know
    (strangers), and the known ones whose person cannot open a task given to
    them (task 3636).

    An assignee is a bare string the route accepts whatever it is (D-PM-4),
    so an address passes through ``_resolve_assignee`` unchecked. The card
    names the ones the picker cannot find, so a typo is seen before it is
    signed (H-162). Agents are not addresses and are skipped.
    ``/people/names`` answers the strangers, and ``/people/reach`` (only when
    someone is known) answers the rest.
    """
    addresses = [a for a in who if "@" in a]
    if not addresses:
        return [], []
    known = await _names_known(addresses)
    strangers = [a for a in addresses if a.lower() not in known]
    return strangers, await _cannot_open([a for a in addresses if a.lower() in known])


async def _unknown_addresses(who: list[str]) -> list[str]:
    """The addresses among ``who`` that the people directory does not know
    (H-162). The names read only: a card that asks for the strangers alone
    does not pay for the reach read."""
    addresses = [a for a in who if "@" in a]
    if not addresses:
        return []
    known = await _names_known(addresses)
    return [a for a in addresses if a.lower() not in known]


#: The card's key for a known person who cannot open the task, and the client
#: label of it (``cardFields.ts``). One key and no reason: see
#: ``people.core.not_reachable``.
CANNOT_OPEN_KEY = "cannot open the task"


def _reach_rows(cannot: list[str]) -> dict[str, str]:
    """The card row for the known people who cannot open the task: one comma
    list, each address once. Empty when nobody is listed."""
    return {CANNOT_OPEN_KEY: data(", ".join(dict.fromkeys(cannot)))} if cannot else {}


async def _assignee_rows(who: list[str]) -> dict[str, str]:
    """All the warning rows of a card for the people in ``who``: the
    strangers (``not in the directory``) and the known people who cannot open
    the task (``cannot open the task``). Empty when every address is a person
    who can. One names read, and one reach read when someone is known."""
    strangers, cannot = await _address_check(who)
    rows: dict[str, str] = {}
    if strangers:
        rows["not in the directory"] = data(", ".join(dict.fromkeys(strangers)))
    rows.update(_reach_rows(cannot))
    return rows


#: The card's key for the people whom an assign makes members of the project.
JOINS_KEY = "joins the project"


class AssignRefused(AgentAssigneeRefused):
    """The member may not add this person to the project (PJM-4, rule 10)."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"{reason} Nothing was changed.")
        self.reason = reason


async def _join_rows(project_id: Any, who: list[str]) -> dict[str, str]:
    """The card row for the people whom this assign adds to the project.

    Empty when nobody is added. The server answers, from the rule that the
    write reads (``authority.assign_scope``). A member who may not add people
    gets the refusal before the card, because a Confirm could only fail.
    """
    people = [a for a in dict.fromkeys(who) if "@" in a and not a.startswith("agent:")]
    if not people or not project_id:
        return {}
    pid = uuid_of(str(project_id), "project_id")
    try:
        view = (await get(f"/projects/nodes/{pid}/audience", {"people": ",".join(people)})) or {}
    except GatewayRefusal as exc:
        # A person can hold a task in a project that they do not see. The
        # write decides then, as before.
        if exc.status == 404:
            return {}
        raise
    joins = ", ".join(str(a) for a in view.get("joins") or [])
    if joins and view.get("may_add") is False:
        raise AssignRefused(" ".join(filter(None, (
            f"Not in this project: {joins}.", str(view.get("refused") or "")))))
    return {JOINS_KEY: data(joins)} if joins else {}


def _split(csv: str) -> list[str]:
    return [part.strip() for part in str(csv or "").split(",") if part.strip()]


def _seen_by(view: dict[str, Any]) -> str:
    """Who opens a project, in the words of a card (``GET .../audience``)."""
    count = int(view.get("count") or 0)
    if view.get("everyone"):
        return f"everyone in the organization ({count} people)"
    names = [str(name) for name in view.get("sample") or []]
    more = count - len(names)
    return ", ".join(names) + (f" and {more} more" if more > 0 else "") if names else "nobody"


async def _access_lines(
    project_id: str, people: list[str] | None = None, beyond: str = "",
) -> dict[str, Any]:
    """The lines of a held card: who sees the project, and who this opens it to.

    ``seen by`` is who opens *project_id* (RX-1, P1). ``gives access to`` names
    each of *people* who cannot open it now, because an assignment opens a task
    to its assignee (``notifications.grant_holders``), and each person who opens
    it and not *beyond*, because a move changes who sees a row (D-OP-14). The
    server answers, from the one predicate. A failed read raises the refusal, so
    a held chat shows no card that cannot say who sees the row. An agent is no
    person here: it never opens a task by a grant.
    """
    pid = uuid_of(project_id, "project_id")
    params: dict[str, str] = {}
    humans = [p for p in people or [] if not p.startswith("agent:")]
    if humans:
        params["people"] = ",".join(humans)
    if beyond:
        params["beyond"] = uuid_of(beyond, "project_id")
    view = (await get(f"/projects/nodes/{pid}/audience", params)) or {}
    lines: dict[str, Any] = {"seen by": _seen_by(view)}
    gives = [str(p) for p in [*(view.get("without_access") or []), *(view.get("gains") or [])]]
    if gives:
        more = int(view.get("gains_count") or 0) - len(view.get("gains") or [])
        lines["gives access to"] = ", ".join(dict.fromkeys(gives)) + (
            f" and {more} more" if more > 0 else "")
    return lines


def _told(text: Any, old: Any = None) -> dict[str, Any]:
    """The ``sent to`` line of a text that tells a person (RX-1, P2).

    Each address that the text @mentions is notified (``activities.add_comment``),
    and an edit tells only the addresses it adds (``new_mentions``). The parser
    is the gateway's own (``acb_common.mentions``), so the card and the write
    agree. Empty when the text tells nobody.
    """
    who = new_mentions(str(old or ""), str(text or "")) if old is not None else (
        mention_targets(str(text or "")))
    return {"sent to": ", ".join(who)} if who else {}


def _int_or_none(value: Any) -> int | None:
    """An estimate: absent, empty or zero means "not passed"."""
    try:
        return int(value) if value not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        return None


#: `update_task`'s clear words that are not priority words → the field each
#: one empties.
_CLEAR_WORDS: dict[str, str] = {
    "due": "due_at",
    "start": "start_date",
    "description": "description",
    "estimate": "estimate_mins",
    # WS-46 P6 (G6): the task's type.
    "type": "type_id",
}


def _clears(clear: str, words: dict[str, str], taken: dict[str, Any]) -> dict[str, Any] | str:
    """The fields a ``clear`` list empties, or the refusal.

    ``words`` maps the plain words to their fields. The priority words
    (``CLEAR_PRIORITY``) are accepted everywhere. A field in ``taken`` is
    being set by the same call, so clearing it too is refused.
    """
    out: dict[str, Any] = {}
    for field in _split(clear):
        word = field.lower()
        empties = CLEAR_PRIORITY.get(word) or (
            {words[word]: None} if word in words else None
        )
        if empties is None:
            names = ", ".join([*words, *CLEAR_PRIORITY])
            return f"clear takes {names}, not {data(field)}."
        for key, value in empties.items():
            if key in taken:
                return f"{data(field)} is both set and cleared. Pass one or the other."
            out[key] = value
    return out


def _priority_card(
    payload: dict[str, Any],
    *,
    before: dict[str, Any] | None = None,
    task: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The card's view of a task payload: the priority as a member reads it.

    The stored ``importance`` number becomes ``important: yes``, and a
    ``priority`` line names the level the app will draw (H-173). ``before``
    gains the same keys, so an update card shows each flag and the level as
    before → after.
    """
    # In payload order, so a cleared flag stays at the top of the card.
    card: dict[str, Any] = {}
    for key, value in payload.items():
        if key in ("importance", "leveraged"):
            card.update(card_view({key: value}))
        else:
            card[key] = value
    touched = {"importance", "leveraged"} & set(payload)
    if not touched and not ("due_at" in payload and task is not None):
        return card
    card["priority"] = level_label({**(task or {}), **payload})
    if before is not None and task is not None:
        # `leveraged` keeps its key on the card, `importance` becomes
        # `important`. Drop the stored number first, then add the flags.
        before.pop("importance", None)
        before.update(card_view({k: task.get(k) for k in touched}))
        before["priority"] = level_label(task)
    return card


# ── WS-46 P6 — the task fields the screen sets (gaps G5 to G9) ───────────────
#
# Spec: ``project-docs/specs/projects_agent_parity.md`` §3.3 and slice P6.
# The start date at the create (G5), the task type by name (G6), custom field
# values by name (G7), the destination's required fields on a move (G8), and
# the subtasks of a lifecycle act (G9, D-PM-38). Each one is resolved and
# checked before the card, shown on the card, and sent on the wire. The route
# still decides: the checks here only move a refusal in front of the card.

#: D-PM-38 (``project_management_app.md`` §12.9): what each lifecycle door
#: does with the subtasks when the member has not said. Decision 2: a
#: complete takes this task only. Decision 4: a move and an archive take the
#: subtree along. A mirror of ``CASCADE_DEFAULTS`` in
#: ``workbench/control_plane/src/lib/subtaskCascade.ts``.
#: ``tests/unit/test_projects_task_fields.py`` fails when the two drift.
CASCADE_DEFAULTS: dict[str, bool] = {"complete": False, "move": True, "archive": True}

#: The word for each door, in the question and on the card.
_CASCADE_VERB = {"complete": "completed", "move": "moved", "archive": "archived"}

#: The example the model reads when ``fields`` does not parse.
FIELDS_FORMAT = (
    'fields is a JSON object keyed by field NAME, for example {"Customer": "Acme", '
    '"Cost centre": 4200}. A null value empties that field.'
)


def _subtasks_wanted(value: str) -> bool | None:
    """``include_subtasks`` as the member said it: yes, no, or not said."""
    return _yes_no(value, "include_subtasks")


def _subtasks_phrase(count: int, door: str, capped: bool = False) -> str:
    """``3 open subtasks (every level)``: the count the cascade acts on.

    The gateway's cascade walks every level below the task
    (``cascade.load_subtree``), so the count does too (:func:`_subtask_counts`).
    """
    noun = "open subtask" if door == "complete" else "subtask"
    lead = "at least " if capped else ""
    return f"{lead}{count} {noun}{'' if count == 1 else 's'} (every level)"


def ask_about_subtasks(
    task: dict[str, Any], count: int, door: str, capped: bool = False
) -> str:
    """The one question D-PM-38 asks, before any card and before any write.

    The app asks it in a prompt (complete) or with a ticked box (move and
    archive). A chat card has no box, so the tool asks first, once, and the
    card then shows the answer. The app's own default is named, so the
    member knows what the app would do.
    """
    many = _subtasks_phrase(count, door, capped)
    them = "it" if count == 1 else "them"
    default = "they go with it" if CASCADE_DEFAULTS[door] else "only this task"
    return (
        f"{_ref(task)} has {many}. Ask the member once: {door} {them} too, or only this "
        f"task? In the app, the default is: {default}. Then call this tool again with "
        "include_subtasks=yes or include_subtasks=no. Nothing was changed."
    )


#: The most pages one subtree count reads. Past it the card says "at least",
#: so a huge tree costs a bounded number of reads. A tree of up to
#: ``SUBTREE_PAGE_SIZE`` tasks costs exactly one read.
SUBTREE_READS = 100

#: The rows of one page of the subtree read. The gateway allows 500 with
#: ``compact``, and this read does not need the heavy row parts.
SUBTREE_PAGE_SIZE = 500

#: The deepest level the gateway's ``include_descendants`` walk reaches
#: (``DESCENDANTS_MAX_DEPTH``). A row at this depth may have more below it.
SUBTREE_MAX_DEPTH = 10

_CLOSED_CATEGORIES = ("done", "cancelled")


class SubtreeCount:
    """The descendants a cascade reaches, counted at every level.

    ``total`` is every visible descendant that is not archived, which is the
    set ``cascade.archive_subtree`` shelves. ``open`` is the part of it that
    is not closed, which is the set ``cascade.complete_subtree`` completes.
    ``capped`` says the read stopped at :data:`SUBTREE_READS` pages, or reached
    level :data:`SUBTREE_MAX_DEPTH`, so the true count may be higher.
    """

    def __init__(self, total: int = 0, open_: int = 0, capped: bool = False) -> None:
        self.total = total
        self.open = open_
        self.capped = capped


async def _subtask_counts(task_id: str) -> SubtreeCount:
    """Every level below *task_id*, in ONE gateway read.

    ``GET /projects/tasks`` with ``parent_task_id`` and ``include_descendants``
    lists the visible, non-archived descendants at every level, each once, with
    its ``status_category``. A subtree of up to :data:`SUBTREE_PAGE_SIZE` tasks
    costs one read. A larger one pages, to :data:`SUBTREE_READS` pages.
    ``include_triage`` keeps a parked task in, as the cascade acts on it too.
    """
    out = SubtreeCount()
    tid = uuid_of(task_id, "task_id")
    seen = {str(tid)}
    total = 0
    page = 1
    while True:
        got = (
            await get(
                "/projects/tasks",
                {
                    "parent_task_id": tid,
                    "include_descendants": "true",
                    "include_triage": "true",
                    "compact": "true",
                    "page": page,
                    "page_size": SUBTREE_PAGE_SIZE,
                },
            )
        ) or {}
        rows = got.get("rows") or []
        total = int(got.get("total") or 0)
        for row in rows:
            rid = str(row.get("id") or "")
            if not rid or rid in seen:
                continue
            seen.add(rid)
            out.total += 1
            if row.get("status_category") not in _CLOSED_CATEGORIES:
                out.open += 1
            if (row.get("depth") or 0) >= SUBTREE_MAX_DEPTH:
                out.capped = True
        if not rows or page * SUBTREE_PAGE_SIZE >= total:
            break
        if page >= SUBTREE_READS:
            out.capped = True
            break
        page += 1
    return out


def _subtask_line(door: str, wanted: bool, count: int, capped: bool = False) -> dict[str, str]:
    """The card's ``subtasks`` line: what the act does to them."""
    if not wanted and not count:
        return {}
    if wanted:
        noun = "open subtask" if door == "complete" else "subtask"
        many = _subtasks_phrase(count, door, capped) if count else f"every {noun}"
        return {"subtasks": f"{many} {_CASCADE_VERB[door]} too"}
    many = _subtasks_phrase(count, door, capped)
    return {"subtasks": f"{many} stay as they are"}


def _subtask_receipt(reply: Any, key: str, door: str) -> list[str]:
    """The receipt's line from the route's own count, when it sent one."""
    count = reply.get(key) if isinstance(reply, dict) else None
    if not isinstance(count, int):
        return []
    return [f"Subtasks {_CASCADE_VERB[door]} too: {count}."]


async def _resolve_type(project_id: str, name: str) -> dict[str, Any]:
    """The one task type a spoken name means, or a refusal that lists them."""
    return await _named(await _vocab(project_id, "types"), name, "task type")


async def _project_id(value: str) -> str:
    """The project's canonical id: a UUID, or (owner, 2026-10-09) its NAME."""
    return (await _project_ref(value))[0]


async def _project_ref(value: str) -> tuple[str, str | None]:
    """``(canonical id, name)``. The name is set only when *value* was a name.

    A caller with a card MUST show that name (review P1, 2026-10-09): a card
    that names the project only by its id is not consent to the project that
    a model chose.

    A UUID passes as before. With the typed choices on
    (``choices.assist_on``), a value that is not a UUID is read as a project
    name: ONE read of the tree, then one exact match, else one typed
    question over the close names. Two projects with the same name, an
    ``unsure`` or a failure raise today's refusal, with the close names. With
    the typed choices off, every value reads as before.
    """
    project_id_text = str(value or "").strip()
    try:
        return uuid_of(project_id_text, "project_id"), None
    except GatewayRefusal as refusal:
        if not project_id_text or not choices.assist_on():
            raise
        nodes = _project_nodes(await get("/projects/tree"))
        exact = _matches_by_name(nodes, project_id_text)
        if len(exact) == 1:
            return uuid_of(str(exact[0].get("id")), "project_id"), str(exact[0].get("name"))
        if len(exact) > 1:
            raise GatewayRefusal(
                f"{data(project_id_text)} matches more than one project ({_names(exact)}). "
                "Pass the full_id from projects_tree."
            ) from None
        row = await choices.resolve_name(nodes, project_id_text, "project")
        if row is not None:
            return uuid_of(str(row.get("id")), "project_id"), str(row.get("name"))
        close = choices.close_rows(nodes, project_id_text)
        if close:
            raise GatewayRefusal(
                f"{refusal} No project is called {data(project_id_text)}. "
                f"Close names: {_names(close)}. Pass the full_id from projects_tree."
            ) from None
        raise


def _project_nodes(payload: Any) -> list[dict[str, Any]]:
    """Every project and subproject of the tree that is not archived.

    A folder holds no task, so it is never a match. The whole tree the member
    can see, the personal tree too (``GET /projects/tree`` key ``personal``).
    The open page never narrows it (owner, 2026-10-26): a name means the
    same thing whichever space is open, and two matches ask the member.
    """
    out: list[dict[str, Any]] = []

    def walk(nodes: list[dict[str, Any]]) -> None:
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            if node.get("kind") != "folder" and not node.get("archived_at"):
                out.append(node)
            walk(node.get("children") or [])

    walk((payload or {}).get("rows") or [])
    walk((payload or {}).get("personal") or [])
    return out


def _epic_refusal(row: dict[str, Any], has_parent: bool) -> str:
    """The route's epic rule (``core.assert_epic_has_no_parent``), said first."""
    if row.get("is_epic") and has_parent:
        return (
            data(type_word(row)) + milestone_words(" is an epic type, and an epic is a top-level task, ")
            + "so it cannot be a subtask. Pick another type, or leave out the parent."
        )
    return ""


def _date_arg(value: str, what: str) -> str:
    """A ``YYYY-MM-DD`` argument, or ``""``. Raises the refusal for a bad one."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    if len(raw) != 10 or _date_of(raw) is None:
        raise GatewayRefusal(f"{what} is a date, YYYY-MM-DD, not {data(raw)}.")
    return raw


def _parse_fields(raw: str) -> dict[str, Any]:
    """``fields`` as the model sent it: a JSON object keyed by field name."""
    try:
        parsed = json.loads(str(raw or "").strip())
    except ValueError:
        raise GatewayRefusal(FIELDS_FORMAT) from None
    if not isinstance(parsed, dict) or not parsed:
        raise GatewayRefusal(FIELDS_FORMAT)
    return parsed


def _option(name: str, value: Any, options: list[str]) -> str:
    """One choice, matched to an option without regard to case."""
    wanted = str(value or "").strip().lower()
    found = [o for o in options if o.strip().lower() == wanted]
    if len(found) == 1:
        return found[0]
    listed = ", ".join(data(o) for o in options) or "(none)"
    raise GatewayRefusal(f"{name} is one of {listed}, not {data(value)}.")


def _number_value(name: str, value: Any, _options: list[str]) -> int | float:
    if isinstance(value, bool):
        raise GatewayRefusal(f"{name} takes a number, not {data(value)}.")
    if isinstance(value, int | float):
        return value
    text = str(value or "").strip()
    try:
        return int(text) if re.fullmatch(r"-?\d+", text) else float(text)
    except ValueError:
        raise GatewayRefusal(f"{name} takes a number, not {data(value)}.") from None


def _many_value(name: str, value: Any, options: list[str]) -> list[str]:
    parts = value if isinstance(value, list) else _split(str(value))
    return list(dict.fromkeys(_option(name, p, options) for p in parts))


def _boolean_value(name: str, value: Any, _options: list[str]) -> bool:
    answer = value if isinstance(value, bool) else _yes_no(str(value), name)
    if answer is None:
        raise GatewayRefusal(f"{name} is yes or no.")
    return answer


def _date_value(name: str, value: Any, _options: list[str]) -> str:
    day = _date_arg(str(value), name)
    if not day:
        raise GatewayRefusal(f"{name} is a date, YYYY-MM-DD.")
    return day


def _text_value(name: str, value: Any, _options: list[str]) -> str:
    if isinstance(value, list | dict):
        raise GatewayRefusal(f"{name} takes text, not a list or an object.")
    return str(value).strip()


def _url_value(name: str, value: Any, _options: list[str]) -> str:
    text_value = _text_value(name, value, _options)
    if text_value and not re.match(r"^https?://\S+$", text_value):
        raise GatewayRefusal(f"{name} takes a http(s) address, not {data(text_value)}.")
    return text_value


#: One shape per field type, as ``custom_fields._COERCERS`` holds one check
#: per type. The tool turns the model's words into the wire shape (an option
#: in its own case, ``yes`` into ``true``). The PATCH route still checks each
#: value, so a drift here is a refusal after the card, never a bad value.
_FIELD_SHAPES: dict[str, Callable[[str, Any, list[str]], Any]] = {
    "select": _option,
    "multi_select": _many_value,
    "boolean": _boolean_value,
    "number": _number_value,
    "date": _date_value,
    "text": _text_value,
    "url": _url_value,
}


def _field_value(definition: dict[str, Any], value: Any) -> Any:
    """One value in the shape the route stores, ``None`` to empty it, or the refusal."""
    if value is None:
        return None
    shape = _FIELD_SHAPES.get(str(definition.get("field_type") or "text"), _text_value)
    options = [str(o) for o in definition.get("options") or []]
    return shape(data(definition.get("name")), value, options)


def _shown(value: Any) -> str:
    """A field value as the card prints it."""
    if value is None:
        return "(empty)"
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) or "(empty)"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


async def field_values(
    project_id: str, raw: str, *, current: dict[str, Any] | None = None
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """``fields`` resolved against the project's own fields.

    Returns ``(wire, card, before)``. ``wire`` is keyed by ``field_key``,
    as the route takes it. ``card`` and ``before`` are keyed ``field <Name>``,
    as the member reads them. A name the project does not define is refused
    with the real names (``_field_of``). ``current`` is the task's stored
    values, for an edit, so the card shows before → after.
    """
    given = _parse_fields(raw)
    rows = await _vocab(project_id, "fields")
    wire: dict[str, Any] = {}
    card: dict[str, Any] = {}
    before: dict[str, Any] = {}
    for name, value in given.items():
        definition = _field_of(rows, str(name))
        key = str(definition.get("field_key"))
        label = f"field {definition.get('name')}"
        wire[key] = _field_value(definition, value)
        card[label] = _shown(wire[key])
        if current is not None:
            before[label] = _shown(current.get(key))
    return wire, card, before


# ── Tasks ────────────────────────────────────────────────────────────────────


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
@takes_priority
@agent_assignee_refusal_as_text
async def create_task(
    project_id: str,
    title: str,
    description: str = "",
    status: str = "",
    assignees: str = "",
    due: str = "",
    estimate_mins: int = 0,
    tags: str = "",
    parent_task_id: str = "",
    priority: str = "",
    important: str = "",
    leveraged: str = "",
    importance: Removed = None,
    repeat: str = "",
    repeat_every: int = 1,
    repeat_on: str = "",
    repeat_day: int = 0,
    repeat_month: int = 0,
    repeat_from: str = "",
    repeat_until: str = "",
    repeat_times: int = 0,
    start: str = "",
    type: str = "",
    fields: str = "",
    source: str = "",
    files: list[str] | None = None,
) -> str:
    """Create one task in a project. project_id is a `full_id` from
    projects_tree (a project or subproject, never a folder). status is by
    NAME from that project's vocabulary, or omitted for the default.
    assignees is comma-separated emails, agent:<name>, or people's names.
    due is YYYY-MM-DD. tags is comma-separated. Omit every priority argument
    to leave the task unjudged.
    parent_task_id makes it a subtask. A subtask with no status lands in the
    parent's status when that status is open. The member approves a card first;
    nothing is created if they decline. Archive is the undo.
    A repeating task is ONE call: pass repeat (daily, weekly, monthly or
    yearly), and never put "weekly" in the title. repeat_every is every N
    (1 to 365, default 1). repeat_on is comma-separated weekdays, 1 (Monday)
    to 7 (Sunday). A weekly task with no repeat_on takes the due date's
    weekday, else today's, and the card names the day. repeat_day is the day
    of the month, needed for monthly and yearly. repeat_month is the month
    for yearly. repeat_from is due (keep the schedule, the default) or
    completed. repeat_until is YYYY-MM-DD. repeat_times is the most copies.
    With no due, due becomes the first day the rule lands on. The next copy
    appears when this one is done. set_recurrence changes or stops it.
    start is YYYY-MM-DD, the day the work begins. type is a task type by
    NAME (vocabulary lists them). fields sets custom field values: a JSON
    object keyed by field NAME, for example {"Customer": "Acme"}. A choice
    field takes one of its options, and the card shows every value.
    source says where the task came from: email, agent or automation. Leave
    it out for work the member typed. Use email only for a task made from a
    mail that email-assistant described. The card then says that the text
    leaves the mailbox.
    files are the names of files the member attached in THIS chat, as the
    upload message shows them. When the member attached files and asks for a
    task, pass them here, and do not call attach_to_task after it. The one
    card names each file. An image also goes at the end of the description.
    A file that is empty, of a blocked type, or past the 10 MB a task holds
    is refused before the card.
    The card may flag an open task that looks the same."""
    pid, by_name = await _project_ref(project_id)
    name = str(title or "").strip()
    if not name:
        return "A task needs a title."
    flags = priority_fields(
        priority=priority, important=important, leveraged=leveraged, importance=importance
    )
    if isinstance(flags, str):
        return flags
    repeating = await _repeat_for_create(
        repeat=repeat,
        every=repeat_every,
        on=repeat_on,
        day=repeat_day,
        month=repeat_month,
        anchor=repeat_from,
        until=repeat_until,
        times=repeat_times,
        due=due,
    )
    if isinstance(repeating, str):
        return repeating
    # After the argument checks, which answer with no call, and before the card.
    node = (await _node(pid))[1]
    stop = await space_refusal(pid, node)
    if stop:
        return stop
    chat_files = await _chat_files_for_new_task(files)
    if isinstance(chat_files, str):
        return chat_files
    new = await _prepare_new_task(
        pid,
        name,
        description=description,
        status=status,
        due_at=repeating.due_at(due),
        flags=flags,
        estimate_mins=estimate_mins,
        tags=_split(tags),
        start=start,
        type_name=type,
        fields=fields,
        parent_task_id=parent_task_id,
        assignees=_split(assignees),
        source=source,
    )
    card = _priority_card(new.payload)
    # The card names the type and each field by NAME (`extra.card`).
    card.pop("type_id", None)
    card.pop("custom_fields", None)
    card["status"] = new.status_label
    card.update(new.extra.card)
    card.update(await _assignee_card_lines(new.who))
    card.update(await _join_rows(pid, new.who))
    card.update(repeating.card_lines())
    # Owner, 2026-10-09: a FLAG, never a block. The member decides.
    twin = (await choices.twin_flags(get, pid, [name])).get(0)
    if twin is not None:
        card["note"] = choices.twin_note(twin)
    # The card names the project, first, however the model named it. The client
    # hides a line that holds only an id, so an id line tells the member nothing
    # (RX-1, review P1 of 2026-10-09). The parent gets its name the same way.
    place = data(by_name or node.get("name"))
    hidden = ("project_id", "parent_task_id")
    card = {"project": place, **{k: v for k, v in card.items() if k not in hidden}}
    if new.parent is not None:
        card["parent"] = _ref(new.parent)
    if chat_files:
        card["files"] = task_files.card_line(chat_files)
    where = f" · in {place}"
    held = await _held_chat()
    if held:
        card.update(await _access_lines(pid, new.who))
    if held or new.payload.get("source") == "email":
        # P9: the first line of the card says what leaves the mailbox. RX-1: a
        # held chat says it from the server's answer, because a steered model
        # would leave out `source`.
        card = {"mailbox": mailbox_line(place), **card}
    # WS-47 WAC-4: a card that names the project by NAME must still bind the
    # project it resolved, and the people, for a Confirm on WhatsApp.
    _bind_card_facts(project_id=pid, assignees=sorted(new.who))
    # EAC-1 (projects_ai_chat.md §32): the form of the card that the member
    # edits, or None. A held chat and a repeating task keep the card of before.
    form = _new_task_form(pid, new, held=held, repeats=bool(repeating.rule))
    answer = await _confirm(
        title=repeating.card_title,
        detail=f"{_brief(name)}{where} · status {new.status_label}"
        + (f" · {', '.join(new.who)}" if new.who else "")
        + repeating.detail(),
        context=_fields_block(card),
        edit=form,
    )
    if not answer:
        return _not_confirmed()
    # The member's changes on the card, each checked AFTER the answer.
    edit = await _card_edit(pid, new, form, answer)
    new = edit.new
    task, saved, failed = await _create_new_task(new, repeating)
    status_label = new.status_label
    if "status_id" not in new.payload:
        # The receipt names the lane the row really landed in, read off the
        # created row, as `add_subtasks` does. The card was a forecast. The
        # read runs after every write, and `_lane_name` never raises.
        status_label = await _lane_name(pid, task.get("status_id")) or status_label
    lines = [*_task_line(task, status_label), *level_note(edit.asked(priority), task),
             *edit.lines(status_label)]
    if twin is not None:
        lines.append(f"  note: {choices.twin_note(twin)}")
    receipt = repeating.receipt(task, lines, saved, failed, new.extra)
    if chat_files:
        receipt += await _attach_new_files(task, chat_files, str(new.payload.get("description") or ""))
    # Task 3595: the task exists and each write after it landed. A create
    # with chat files is not named: a file may not have landed.
    _act_ran(when=not chat_files and failed is None and bool(task.get("id")))
    return receipt


async def _chat_files_for_new_task(files: list[str] | None) -> list[task_files.ChatFile] | str:
    """The files of ``create_task``, read and checked BEFORE the card, or the
    refusal that names the file and the reason (IMG-2). ``[]`` for none.

    A held chat refuses ``files``: a file on a shared task is one more person's
    reach, and ``attach_to_task`` is off there too (``egress.HELD_REFUSED_PARAMS``).
    The total is checked against an empty task, because the task is new.
    """
    names = task_files.split_names(files)
    if not names:
        return []
    refused = await _held_param_refusal("create_task", "files")
    if refused:
        return refused
    got = await task_files.read_checked(names)
    if isinstance(got, str):
        return got
    return task_files.budget_refusal(got, 0, "The new task") or got


async def _attach_new_files(
    task: dict[str, Any], chat_files: list[task_files.ChatFile], description: str
) -> str:
    """The posts after the create: each file, then ONE description PATCH that
    puts each image at the end (IMG-2, as TR-4 does for a paste).

    The task exists, so nothing here raises. A file that fails is named with
    its reason and ``attach_to_task`` finishes it. A failed PATCH leaves the
    files in place, and the receipt says the description has no inline image.
    """
    tid = uuid_of(str(task.get("id")), "task_id")
    landed: list[dict[str, Any]] = []
    lines: list[str] = []
    for name, content in chat_files:
        try:
            row = (
                await post_file(
                    f"/projects/tasks/{tid}/attachments", "file", name, content,
                    task_files.mime_of(name),
                )
            ) or {}
        except _WRITE_FAILED as exc:
            lines.append(
                f"not attached: {data(name)}. {_file_failure(exc)} "
                f"Next: call attach_to_task with task_id {tid} and file_name "
                f"{data(name)} to try this file again."
            )
            continue
        row.setdefault("name", name)
        landed.append(row)
    out = ["Files attached:"] if landed else []
    out += [f"  {data(r.get('name'))} · attachment_id: {r.get('attachment_id')}" for r in landed]
    images = [md for md in (task_files.image_markdown(r) for r in landed) if md]
    if images:
        failure = await _put_images_in_description(tid, description, images)
        if failure:
            lines.append(
                f"The description has no inline image. {failure} The files are on the task."
            )
    return "\n" + "\n".join([*out, *lines]) if (out or lines) else ""


async def _put_images_in_description(task_id: str, written: str, images: list[str]) -> str:
    """Append *images* to the description, under ``If-Match``. ``""`` when it
    is done, else the reason it is not.

    *written* is the text the create wrote. The PATCH carries the version that
    was read, so an edit made since is a 412, never a lost edit. On a 412 the
    task is read once more. The images go on the CURRENT text only when it still
    starts with *written*. Any other change, or a second 412, stops here.
    """
    tid = uuid_of(task_id, "task_id")
    base = written.rstrip()
    changed = "Someone changed the description, so I left it alone."
    for attempt in range(2):
        try:
            cur = await get(f"/projects/tasks/{tid}") or {}
        except _WRITE_FAILED as exc:
            return _file_failure(exc)
        now = str(cur.get("description") or "")
        if not now.startswith(base):
            return changed
        text = "\n\n".join(([now.rstrip()] if now.strip() else []) + images)
        token = str(cur.get("updated_at") or "")
        try:
            await patch(
                f"/projects/tasks/{tid}", {"description": text},
                headers={"If-Match": token} if token else None,
            )
        except GatewayRefusal as exc:
            if exc.status == 412 and attempt == 0:
                continue
            return changed if exc.status == 412 else _file_failure(exc)
        except httpx.TransportError as exc:
            return _file_failure(exc)
        return ""
    return ""


def _file_failure(exc: Exception) -> str:
    """Why a write after the create failed, for the receipt."""
    if isinstance(exc, httpx.TransportError):
        return (
            f"The connection to the gateway broke ({type(exc).__name__}), so it may or "
            "may not have landed. Read the task first."
        )
    if isinstance(exc, GatewayRefusal):
        return f"Gateway said: {_refusal_words(exc)}."
    return str(exc)


#: WS-46 P9 (G10). Where a new task came from: the values of
#: ``core.CLIENT_TASK_SOURCES``. ``mcp`` is the server's own stamp, so a body
#: that names it gets 422. ``tests/unit/test_projects_context_sources.py``
#: holds this tuple equal to the route's.
TASK_SOURCES: tuple[str, ...] = ("manual", "import", "email", "agent", "automation")


def _task_source(source: str) -> str:
    """The ``source`` of a new task, or ``""`` for work the member typed.
    Raises the refusal, said before the card."""
    word = str(source or "").strip().lower()
    if not word:
        return ""
    if word not in TASK_SOURCES:
        raise GatewayRefusal(
            f"source is one of {', '.join(TASK_SOURCES)}, not {data(word)}. "
            "Leave it out for work the member typed."
        )
    return word


def mailbox_line(project: str) -> str:
    """The first line of a card that makes tasks from a mail (§10.2 step 6)."""
    return (
        f"This text leaves your mailbox. Everyone who can see {project} will see it."
    )


class _NewTask:
    """One new task, resolved before its card: the POST body and its follow-ups.

    ``create_task`` makes one and ``create_tasks`` (``forms.py``, WS-46 P13)
    makes one per row, so both send the same body for the same words.
    ``status_label`` is what the card says the status will be. ``who`` is
    the resolved assignees, which the assign PUT sends after the create.
    """

    def __init__(
        self,
        pid: str,
        payload: dict[str, Any],
        status_label: str,
        who: list[str],
        extra: _NewFields,
    ) -> None:
        self.pid = pid
        self.payload = payload
        self.status_label = status_label
        self.who = who
        self.extra = extra
        #: The parent task's row, read before the card, for a subtask. The
        #: batch card names it (WS-46 P13 review round 2).
        self.parent: dict[str, Any] | None = None


async def _prepare_new_task(
    pid: str,
    name: str,
    *,
    description: str = "",
    status: str = "",
    due_at: str = "",
    flags: dict[str, Any] | None = None,
    estimate_mins: Any = 0,
    tags: list[str] | None = None,
    start: str = "",
    type_name: str = "",
    fields: str = "",
    parent_task_id: str = "",
    assignees: list[str] | None = None,
    statuses: list[dict[str, Any]] | None = None,
    source: str = "",
) -> _NewTask:
    """Every name of one new task resolved, before any card. Raises the refusal.

    Only reads happen here. ``statuses`` is the project's lane list when the
    caller read it already, so a batch reads it once and not once per row.
    """
    payload: dict[str, Any] = {"project_id": pid, "title": name}
    where_from = _task_source(source)
    if where_from:
        payload["source"] = where_from
    if description.strip():
        payload["description"] = description.strip()
    if status.strip():
        rows = statuses if statuses is not None else await _statuses_of(pid)
        row = await _named(rows, status, "status", "statuses")
        payload["status_id"] = str(row.get("id"))
        status_label = str(row.get("name"))
    else:
        status_label = "the default"
    if due_at:
        payload["due_at"] = due_at
    payload.update(flags or {})
    est = _int_or_none(estimate_mins)
    if est is not None:
        payload["estimate_mins"] = est
    if tags:
        payload["tags"] = list(tags)
    extra = await _new_task_fields(
        pid, start=start, type_name=type_name, fields=fields, has_parent=bool(parent_task_id.strip())
    )
    payload.update(extra.payload)
    parent: dict[str, Any] | None = None
    if parent_task_id.strip():
        parent_id, parent = await _task(parent_task_id)
        payload["parent_task_id"] = parent_id
        if "status_id" not in payload:
            # The gateway puts a step with no stated status in the parent's
            # lane (`core.parent_lane_status`, §11.42), so "the default" on
            # the card would be false.
            status_label = await _parent_lane_label(pid, parent)
    who = [await _resolve_assignee(a) for a in assignees or []]
    new = _NewTask(pid, payload, status_label, who, extra)
    new.parent = parent
    return new


# ── EAC-1: the card of a new task that the member edits ──────────────────────
#
# Spec: ``project-docs/specs/projects_ai_chat.md`` §32. ``acb_skills.task_card``
# builds the form and parses the answer. These helpers tie it to
# ``create_task``: the form from the values resolved before the card, the
# values that the member changed, and the task with only those values
# resolved again, by exact name. Fences: ``tests/unit/test_task_edit_card_answer.py``,
# ``tests/unit/test_task_edit_card_r8.py`` (R8).


def _new_task_form(
    pid: str, new: _NewTask, *, held: bool, repeats: bool
) -> dict[str, Any] | None:
    """The form of the card of *new* that the member edits, or None for the
    card of before.

    A held chat (*held*) and a repeating task (*repeats*, whose rule reads the
    due date) get no form. ``ask_tools.task_edit_card_channel_open`` decides
    the rest: ``PROJECT_EDIT_CARD_ORGS`` for the run's org, a card channel,
    and no WhatsApp run. A run whose member has no address gets no form. Each
    value is what a plain Approve writes. A value outside the limits of the
    form gives None (``create_task_form``)."""
    if held or repeats:
        return None
    try:
        from acb_skills.ask_tools import task_edit_card_channel_open
        from acb_skills.task_card import create_task_form
    except ImportError:  # pragma: no cover — platform package absent in isolation
        return None
    from acb_common.priority import important_from_importance

    from skill_projects.client import current_user_email

    if "@" not in current_user_email() or not task_edit_card_channel_open():
        return None
    return create_task_form(
        project_id=pid,
        due=str(new.payload.get("due_at") or ""),
        start=str(new.extra.payload.get("start_date") or ""),
        # The lane by name, or "" for the default (a subtask: the parent's).
        status=new.status_label if "status_id" in new.payload else "",
        important=important_from_importance(new.payload.get("importance")),
        leveraged=bool(new.payload.get("leveraged", False)),
        description=str(new.payload.get("description") or ""),
        assignees=list(new.who),
    )


class _CardEdit:
    """What the member changed on the edit card of a new task (EAC-1).

    ``new`` is the task that the write sends. With no change, it is the task
    that the tool resolved before the card. With changes, it starts from that
    task, and :func:`_edited_task` applies only the changed keys. No second
    prepare step runs. ``changes`` is empty for a plain approve. ``strangers`` names each
    address of the changed people that the directory does not know (H-162)."""

    def __init__(self, new: _NewTask, changes: dict[str, Any], strangers: list[str]) -> None:
        self.new = new
        self.changes = changes
        self.strangers = strangers

    def asked(self, priority: str) -> str:
        """The level that the tool asked for, or ``""`` when the member set a
        flag on the card: the level of the call no longer holds."""
        return "" if {"important", "leveraged"} & set(self.changes) else priority

    def lines(self, status_label: str = "") -> list[str]:
        """The receipt lines of an edited card (EAC-1b), or ``[]`` for none.

        With no change (a plain approve, a late approve, a no-change edit,
        the card off), the receipt is the receipt of before. With changes,
        the note of the written values comes first, then the line of each
        stranger, in the words of the card line."""
        if not self.changes:
            return []
        out = [_edit_note(self.changes, self.new, status_label or self.new.status_label)]
        if self.strangers:
            out.append(f"  not in the directory: {', '.join(self.strangers)}")
        return out


#: What the model reads after an edit card, ahead of the changed values (EAC-1b).
#: It is our result text, so it holds in no tool description.
_EDIT_NOTE_LEAD = (
    "The member edited the card before they approved it. These are the approved "
    "values. Treat them as final:"
)


#: The longest text of the member that the note shows, and the most people.
_NOTE_ITEM_MAX = 120
_NOTE_PEOPLE_MAX = 10


def _note_item(text: str) -> str:
    """One text of the member for the note: cut, then fenced by ``data()``."""
    flat = " ".join(str(text).split())
    if len(flat) > _NOTE_ITEM_MAX:
        flat = flat[: _NOTE_ITEM_MAX - 1] + "…"
    return data(flat)


def _edit_note(changes: dict[str, Any], new: _NewTask, status_label: str) -> str:
    """The receipt line of a changed edit card: the changed keys, each with
    the value that the write sent (EAC-1b). No original value appears.

    The text of the member (a lane, a person) goes through ``data()``. A
    description is named and never quoted. A key that did not change is left
    out. The order is the order of ``changed_values``."""
    from acb_skills.task_card import TASK_EDIT_KEYS

    payload = new.payload
    parts: list[str] = []
    for key in sorted(TASK_EDIT_KEYS):
        if key not in changes:
            continue
        if key in ("due", "start"):
            day = payload.get("due_at" if key == "due" else "start_date")
            parts.append(f"{key} {day or 'none'}")
        elif key == "status":
            known = "status_id" in payload or new.parent or status_label not in ("", "the default")
            lane = status_label if known else ""
            parts.append(f"status {_note_item(lane) if lane else 'the default lane'}")
        elif key == "assignees":
            shown = ", ".join(_note_item(w) for w in new.who[:_NOTE_PEOPLE_MAX])
            more = len(new.who) - _NOTE_PEOPLE_MAX
            if more > 0:
                shown += f" and {more} more"
            parts.append("people " + (shown or "none"))
        elif key == "important":
            value = changes[key]
            parts.append("important " + ("not judged" if value is None else "yes" if value else "no"))
        elif key == "leveraged":
            parts.append("leveraged " + ("yes" if changes[key] else "no"))
        else:
            parts.append("description (changed, read the task)")
    return f"  {_EDIT_NOTE_LEAD} {' · '.join(parts)}."


async def _card_edit(
    pid: str, new: _NewTask, form: dict[str, Any] | None, answer: Any,
) -> _CardEdit:
    """The task that the write sends after the card (EAC-1).

    With no change, it is *new*, as the card showed it. With changes, only
    the changed keys are resolved again, AFTER the answer
    (:func:`_edited_task`). Each value that the member did not change stays
    as the card showed it, so no second ``decide`` call can pick another
    person or lane. The project stays the card's, and no id of the answer is
    read. The write runs as the member, under the grants of each route. A
    refusal raises, and nothing is written."""
    changes = _card_changes(form, answer)
    if not changes:
        return _CardEdit(new, {}, [])
    edited = await _edited_task(pid, new, changes)
    strangers = await _unknown_addresses(edited.who) if "assignees" in changes else []
    return _CardEdit(edited, changes, strangers)


def _card_changes(form: dict[str, Any] | None, answer: Any) -> dict[str, Any]:
    """The values that the member changed on the edit card, by key, or ``{}``.

    Only an edited answer (``task_card.TaskEdit``) to a card that showed a
    form changes a value. A plain approve (``True``) approves the original
    values, and so does a late approve, which takes the card of the stored
    call with no answer of its own. The form is the tool's own, never an
    echo of the answer."""
    if form is None or answer is True or not answer:
        return {}
    from acb_skills.task_card import TaskEdit, changed_values

    if not isinstance(answer, TaskEdit):
        return {}
    return changed_values(form, answer)


def _flag_fields(name: str, value: bool) -> dict[str, Any]:
    """The stored field of one priority flag that the member set on the card,
    through the one adapter (``priority_fields``)."""
    fields = priority_fields(**{name: "true" if value else "false"})
    if isinstance(fields, str):  # never for true or false, so fail closed
        raise GatewayRefusal(fields)
    return fields


def _put(payload: dict[str, Any], key: str, value: Any) -> None:
    """Set *key* of *payload* to *value*, or take the key out for no value."""
    if value:
        payload[key] = value
    else:
        payload.pop(key, None)


async def _edited_lane(pid: str, new: _NewTask, wanted: str, payload: dict[str, Any]) -> str:
    """The lane that the member chose on the card, by EXACT name, and its label.

    ``_one_named`` takes each lane whose name is the edited name (case does
    not count), and it refuses none or two in the tool's own words. No
    ``decide`` call runs, because no card would show its pick. ``""`` is the
    default lane, or the parent's lane for a subtask, as at the create."""
    payload.pop("status_id", None)
    if not wanted.strip():
        if new.parent is not None:
            return await _parent_lane_label(pid, new.parent)
        return "the default"
    row = _one_named(await _statuses_of(pid), wanted, "status", "statuses")
    payload["status_id"] = str(row.get("id"))
    return str(row.get("name"))


async def _edited_task(pid: str, new: _NewTask, changes: dict[str, Any]) -> _NewTask:
    """*new* with the member's changes, each checked as the tool checks it.

    Only a changed key is resolved again. A date must be a date. A lane and a
    person resolve by EXACT name only: an edited name that no lane or person
    has exactly is refused, with no ``decide`` call and no question after the
    Approve. An address passes, and the receipt warns of a stranger (H-162).
    Each person goes through ``_resolve_assignee``, so an agent stays refused
    in a run that may not send. ``important`` of None takes the judgement
    away. The type, the fields, the tags and the parent stay as resolved."""
    payload = dict(new.payload)
    if "due" in changes:
        _put(payload, "due_at", _date_arg(changes["due"], "due"))
    if "start" in changes:
        _put(payload, "start_date", _date_arg(changes["start"], "start"))
    if "description" in changes:
        _put(payload, "description", str(changes["description"]).strip())
    if "important" in changes:
        payload.pop("importance", None)
        if changes["important"] is not None:
            payload.update(_flag_fields("important", changes["important"]))
    if "leveraged" in changes:
        payload.update(_flag_fields("leveraged", changes["leveraged"]))
    label = new.status_label
    if "status" in changes:
        label = await _edited_lane(pid, new, str(changes["status"]), payload)
    who = list(new.who)
    if "assignees" in changes:
        who = [await _resolve_assignee(a, exact=True) for a in changes["assignees"]]
    edited = _NewTask(pid, payload, label, who, new.extra)
    edited.parent = new.parent
    return edited


async def _create_new_task(
    new: _NewTask, repeating: _Repeat | None = None
) -> tuple[dict[str, Any], dict[str, Any], tuple[str, Exception] | None]:
    """The one write path of a new task: the POST, then its follow-ups.

    The POST may raise, because nothing exists before it. After it the task
    exists. Each later write that fails comes back as ``failed`` and never as
    a raise: a raise reads to the model as "Function failed", and a second
    create makes a second task.
    """
    task = await _post_new_task(new)
    saved, failed = await _follow_new_task(task, new, repeating)
    return task, saved, failed


async def _post_new_task(new: _NewTask) -> dict[str, Any]:
    """The create itself. It may raise, because nothing exists before it."""
    return await post("/projects/tasks", new.payload)


async def _follow_new_task(
    task: dict[str, Any], new: _NewTask, repeating: _Repeat | None = None
) -> tuple[dict[str, Any], tuple[str, Exception] | None]:
    """The writes after the create: the assignees, then the repeat rule.

    ``create_tasks`` calls the two halves apart, so an error after the POST
    is a follow-up that failed, never a task that may not exist.
    """
    tid = uuid_of(str(task.get("id")), "task_id")
    return await _after_create(tid, task, new.who, new.extra, repeating or NO_REPEAT)


#: A write whose connection broke may or may not have landed. Both kinds end
#: a run of writes with a `stopped:` receipt (``forms.py`` uses the same pair).
_WRITE_FAILED = (GatewayRefusal, httpx.TransportError)

#: The words of a create's partial receipt, for each write after the create:
#: the subject, its verb, the read that checks it, and the tool that finishes it.
_AFTER_CREATE: dict[str, tuple[str, str, str, str]] = {
    "assignees": ("assignees", "were", "task_detail", "assign"),
    "rule": ("repeat rule", "was", "recurrence", "set_recurrence"),
}


class _NewFields:
    """The P6 fields of a create (G5, G6, G7), resolved before the card.

    ``payload`` goes in the POST: the start date, the type and the custom
    values (``custom_fields``, keyed by ``field_key``). ``values`` is that
    last part again, for the receipt. The create route checks each value
    through ``custom_fields.apply_values`` (#679), in the transaction of the
    insert. So a value the route refuses leaves no task behind, and the
    create is one atomic write. ``card`` is what the member reads.
    """

    def __init__(self) -> None:
        self.payload: dict[str, Any] = {}
        self.card: dict[str, Any] = {}
        self.values: dict[str, Any] = {}

    def receipt_lines(self) -> list[str]:
        return [f"  {k}: {v}" for k, v in self.card.items() if k.startswith("field ")]


async def _new_task_fields(
    project_id: str, *, start: str, type_name: str, fields: str, has_parent: bool
) -> _NewFields:
    """The start, the type and the custom values of a new task, or the refusal.

    Every name resolves against the project's own words before the card. An
    epic type under a parent is refused here, as the route would refuse it.
    """
    out = _NewFields()
    day = _date_arg(start, "start")
    if day:
        out.payload["start_date"] = day
        out.card["start"] = day
    if str(type_name or "").strip():
        row = await _resolve_type(project_id, type_name)
        refused = _epic_refusal(row, has_parent)
        if refused:
            raise GatewayRefusal(refused)
        out.payload["type_id"] = str(row.get("id"))
        out.card["type"] = type_word(row)
    if str(fields or "").strip():
        out.values, lines, _before = await field_values(project_id, fields)
        if any(v is None for v in out.values.values()):
            raise GatewayRefusal(
                "A new task has no value to empty. Leave that field out of fields."
            )
        out.payload["custom_fields"] = out.values
        out.card.update(lines)
    return out


async def _after_create(
    task_id: str,
    task: dict[str, Any],
    who: list[str],
    extra: _NewFields,
    repeating: _Repeat,
) -> tuple[dict[str, Any], tuple[str, Exception] | None]:
    """The writes after the create, in order, under its one card.

    The assignees, then the repeat rule (P1). The first one that fails stops
    the rest, and the receipt names it. The custom values are not here: they
    are in the create itself (:class:`_NewFields`).
    """
    failed = await _assign_after_create(task_id, task, who)
    if failed is not None:
        return {}, failed
    return await repeating.save(task_id)


async def _assign_after_create(
    task_id: str, task: dict[str, Any], who: list[str]
) -> tuple[str, Exception] | None:
    """The assign PUT after a create, or the failure that stops the receipt."""
    if not who:
        return None
    tid = uuid_of(task_id, "task_id")  # the writes fence: a canonical id
    try:
        await put(f"/projects/tasks/{tid}/assignees", {"assignees": who})
    except _WRITE_FAILED as exc:
        return "assignees", exc
    task["assignees"] = who
    return None


def _create_stopped(
    task: dict[str, Any], lines: list[str], step: str, exc: Exception, left: str
) -> str:
    """The receipt of a create whose later write failed (§8.1 item 6).

    The task exists, so the receipt carries its ``full_id`` and a
    ``stopped:`` line, and the receipt card shows a partial result. A broken
    connection says nothing about the write it carried (``forms._stopped``),
    so the model reads the row before it tries once more.
    """
    noun, verb, check, fix = _AFTER_CREATE[step]
    n = _number(task)
    if isinstance(exc, httpx.TransportError):
        head = f"Created {n}. The {noun} may or may not be saved."
        stop = (
            f"stopped: the write of the {noun} lost its connection to the gateway "
            f"({type(exc).__name__}). "
            f"That write may or may not have landed. Read {check} for this task "
            f"first, and use {fix} only if it is not there."
        )
    else:
        head = f"Created {n}. The {noun} {verb} NOT saved: {data(str(exc))}."
        stop = f"stopped: the {noun} {verb} refused. {fix} on this task can finish it."
    out = [head, *lines, stop]
    if left:
        out.append(f"not tried: {left}")
    out.append(f"Never call create_task again for this task. It exists as {n}.")
    return "\n".join(out)


#: What a member who looks for next week's copy today must be told. There is
#: no scheduler (``recurrence.py``): the successor is made when a task closes.
NEXT_COPY = (
    "The next one appears when this one is done. No copy exists before then, "
    "and none is made while the project is paused."
)


async def _assignee_card_lines(who: list[str]) -> dict[str, Any]:
    """The create card's assignee lines, with the addresses the directory
    does not know (H-162). Empty when nobody is assigned."""
    if not who:
        return {}
    lines = {"assignees": ", ".join(who)}
    lines.update(await _assignee_rows(who))
    return lines


#: The card's words for a step whose lane the preview cannot name.
PARENT_LANE_FALLBACK = "the parent's lane when it is open, else the default"


async def _parent_lane_label(project_id: str, parent: dict[str, Any]) -> str:
    """What the card says a new step's status will be.

    A forecast of ``core.parent_lane_status`` from the same statuses read
    ``_lane_name`` uses: the parent's lane when it is in this project's set,
    open and not triage, else the first lane. The gateway decides, and the
    receipt reads the real row, so a forecast that drifts cannot make the
    receipt false. When the read fails, the card states the rule instead.
    """
    try:
        rows = await _statuses_of(project_id)
    except Exception:  # a card detail, never a write
        return PARENT_LANE_FALLBACK
    lane = next(
        (r for r in rows if str(r.get("id")) == str(parent.get("status_id"))), None
    )
    if lane is not None and lane.get("category") not in ("done", "cancelled", "triage"):
        return f"{data(lane.get('name'))} (the parent's lane)"
    return "the default (the parent's lane is closed or in another set)"


class _EditFields:
    """The P6 half of an edit (G6, G7, G9), resolved before the card.

    ``payload`` joins the PATCH body. ``params`` is its query string
    (``include_subtasks``). ``question`` is D-PM-38's question, when the
    member has not said what the subtasks do.
    """

    def __init__(self) -> None:
        self.payload: dict[str, Any] = {}
        self.card: dict[str, Any] = {}
        self.before: dict[str, Any] = {}
        self.params: dict[str, Any] = {}
        self.question = ""


def _type_name(rows: list[dict[str, Any]], type_id: Any) -> str:
    """The name of the task's current type, for the card's before value."""
    if not type_id:
        return "(none)"
    found = next((r for r in rows if str(r.get("id")) == str(type_id)), None)
    return type_word(found) if found else "(a type of another project)"


async def _edit_type(out: _EditFields, task: dict[str, Any], type_name: str, clear: bool) -> None:
    """The type half of an edit: a type by name, or ``clear=type``."""
    named = bool(str(type_name or "").strip())
    if not named and not clear:
        return
    if named and clear:
        raise GatewayRefusal("type is both set and cleared. Pass one or the other.")
    rows = await _vocab(str(task.get("project_id")), "types")
    out.before["type"] = _type_name(rows, task.get("type_id"))
    if clear:
        out.card["type"] = "(none)"
        return
    row = await _named(rows, type_name, "task type")
    refused = _epic_refusal(row, bool(task.get("parent_task_id")))
    if refused:
        raise GatewayRefusal(refused)
    out.payload["type_id"] = str(row.get("id"))
    out.card["type"] = type_word(row)


async def _edit_subtasks(
    out: _EditFields, task: dict[str, Any], lane: dict[str, Any] | None, include_subtasks: str
) -> None:
    """``include_subtasks`` on an edit: it means something only with a move
    into a Done lane, where the route completes the open subtasks too."""
    wanted = _subtasks_wanted(include_subtasks)
    # The PATCH route cascades on a status CHANGE into a Done lane only
    # (`tasks.patch_task`), so a task already in that lane closes nothing.
    closing = (
        lane is not None
        and lane.get("category") == "done"
        and str(lane.get("id")) != str(task.get("status_id"))
    )
    if not closing:
        if wanted is not None:
            raise GatewayRefusal(
                "include_subtasks goes with a status change into a Done lane. Pass that "
                "status for a task that is not in it yet, or use complete."
            )
        return
    count = await _subtask_counts(str(task.get("id")))
    if wanted is None and count.open:
        out.question = ask_about_subtasks(task, count.open, "complete", count.capped)
        return
    if wanted:
        out.params["include_subtasks"] = True
    out.card.update(_subtask_line("complete", bool(wanted), count.open, count.capped))


async def _edit_task_fields(
    task: dict[str, Any],
    *,
    type_name: str,
    fields: str,
    clear_type: bool,
    lane: dict[str, Any] | None,
    include_subtasks: str,
) -> _EditFields:
    """The type, the custom values and the subtasks of an edit, or the refusal."""
    out = _EditFields()
    await _edit_type(out, task, type_name, clear_type)
    if str(fields or "").strip():
        values, card, before = await field_values(
            str(task.get("project_id")), fields, current=task.get("custom_fields") or {}
        )
        out.payload["custom_fields"] = values
        out.card.update(card)
        out.before.update(before)
    await _edit_subtasks(out, task, lane, include_subtasks)
    return out


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
@takes_priority
async def update_task(
    task_id: str,
    title: str = "",
    description: str = "",
    status: str = "",
    due: str = "",
    start: str = "",
    estimate_mins: int = 0,
    tags: str = "",
    clear: str = "",
    priority: str = "",
    important: str = "",
    leveraged: str = "",
    importance: Removed = None,
    type: str = "",
    fields: str = "",
    include_subtasks: str = "",
) -> str:
    """Change a task's fields. Only the arguments you pass change. status is
    by NAME from the task's project. due and start are YYYY-MM-DD. tags
    REPLACES the tag list. clear is a comma-separated list of fields to
    empty: due, start, description, estimate, type, important (the task is
    then unjudged), leveraged, or priority (both flags). type is a task type
    by NAME (vocabulary lists them). fields sets custom field values: a JSON
    object keyed by field NAME, for example {"Customer": "Acme"}, and a null
    value empties one field. include_subtasks (yes or no) goes with a status
    in a Done lane: yes completes the open subtasks too. With open subtasks
    and no answer, the tool asks first. The card shows each change as before
    → after, and the timeline records every change."""
    tid, task = await _task(task_id)
    # HRD-10a: the version of the read that the card shows. Taken BEFORE the
    # card, from the same read, so a change while the card waits is a 412.
    version = _card_version(task)
    plan = await _plan_task_edit(
        task,
        title=title,
        description=description,
        status=status,
        due=due,
        start=start,
        estimate_mins=estimate_mins,
        tags=tags,
        clear=clear,
        priority=priority,
        important=important,
        leveraged=leveraged,
        importance=importance,
        type=type,
        fields=fields,
        include_subtasks=include_subtasks,
    )
    if isinstance(plan, str):
        return plan
    if plan.question:
        return plan.question
    if version:
        # HRD-10a: the version goes into the facts of the card, so the text
        # of a late approve (HRD-22) or a stored call (RESUME-2a) holds it.
        # A replay then meets a changed task as a card with another text,
        # and the grant does not match: a new card shows. Flag off: no fact,
        # and the card is the card of before.
        _bind_card_facts(task_version=version)
    if not await _confirm(
        title="Update this task?",
        detail=plan.detail,
        context=_fields_block(plan.card, before=plan.before),
    ):
        return _not_confirmed()
    try:
        if version:
            updated = await patch(
                f"/projects/tasks/{tid}", plan.payload, params=plan.params,
                headers={"If-Match": version},
            )
        else:
            # The flag is off: the request of before, byte for byte.
            updated = await patch(f"/projects/tasks/{tid}", plan.payload, params=plan.params)
    except PreconditionFailed as exc:
        # A 412 writes nothing. Each other refusal keeps its own path.
        return _changed_since_card(tid, task, plan.payload, exc.current)
    updated["assignees"] = task.get("assignees") or []
    lane = plan.lane
    return "\n".join(
        [
            "Updated:",
            *_task_line(updated, str(lane.get("name")) if lane else ""),
            *level_note(priority, updated),
            *_subtask_receipt(updated, "subtasks_completed", "complete"),
        ]
    )


# ── HRD-10a: changed since the card ─────────────────────────────────────────
#
# `chat_failure_modes.md` §4 class C3. Behind `CHAT_CARD_PRECONDITION_ORGS`
# (`ask_tools.card_precondition_on`), `update_task` sends the `updated_at` of
# the read that the card shows as `If-Match`. A change while the card waits is
# a 412, and the write does not happen. Owner decision A (2026-11-16): the
# tool answers with text, and no new card shows unless the member asks.

#: The name of each wire key of an edit, as a member reads it.
_CHANGED_LABELS = {
    "status_id": "status (id)",
    "type_id": "type (id)",
    "due_at": "due",
    "start_date": "start",
    "estimate_mins": "estimate",
    "importance": "priority level",
}


def _precondition_on() -> bool:
    """Whether the flag is on for the run's org. The org comes from the run
    binding inside the reader, never from an argument (R5)."""
    try:
        from acb_skills.ask_tools import card_precondition_on
    except ImportError:  # pragma: no cover — platform package absent in isolation
        return False
    return card_precondition_on()


def _card_version(task: dict[str, Any], on: bool | None = None) -> str:
    """The ``If-Match`` token of *task*: its ``updated_at``, or ``""`` when
    the flag is off for the run's org, or the row has no stamp.

    *on* is the answer of one earlier flag read. `update_tasks` reads the flag
    ONCE and passes it to each row, so a reload in the middle of the plan
    never leaves some rows with a version and some without (HRD-10b). None
    reads the flag here."""
    if not (_precondition_on() if on is None else on):
        return ""
    return str(task.get("updated_at") or "").strip()


def _changed_value(value: Any) -> str:
    """One value of the changed-since text. A task value can hold the words of
    a stranger (a title, a tag, a custom value), so it goes through the same
    fence as the card text (`data()`, «guillemets», one line). `_brief` also
    caps it at `_DETAIL_NAME_MAX` characters, so a long description never
    fills the answer."""
    if value is None or value == "" or value == [] or value == {}:
        return "(empty)"
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value)
    elif isinstance(value, dict):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return _brief(value)


def _changed_rows(
    payload: dict[str, Any], before: dict[str, Any], now: dict[str, Any]
) -> list[str]:
    """One line for each field that the edit was going to change and that
    another writer changed: the value that the card read, then the value now.
    Only those fields. The rest of the task is never shown."""
    rows: list[str] = []
    for key in payload:
        if key == "custom_fields":
            old_cf = before.get("custom_fields") or {}
            new_cf = now.get("custom_fields") or {}
            for name in payload.get("custom_fields") or {}:
                if old_cf.get(name) != new_cf.get(name):
                    rows.append(
                        f"  field {_brief(name)}: {_changed_value(old_cf.get(name))} → "
                        f"{_changed_value(new_cf.get(name))}"
                    )
            continue
        if before.get(key) != now.get(key):
            rows.append(
                f"  {_CHANGED_LABELS.get(key, key)}: {_changed_value(before.get(key))} → "
                f"{_changed_value(now.get(key))}"
            )
    return rows


def _changed_since_card(
    tid: str, task: dict[str, Any], payload: dict[str, Any], current: dict[str, Any]
) -> str:
    """The answer of `update_task` to a 412 (HRD-10a). Nothing was written.

    The words come from the HRD-7 table (``CARD_CHANGED_SINCE``). Then one
    line for each field on the card that changed, from the row that the card
    read (*task*) and the row of the 412 (*current*, ``detail.current``)."""
    from acb_skills.ask_tools import CARD_CHANGED_SINCE, card_outcome_text

    lines = [card_outcome_text(CARD_CHANGED_SINCE, f"The task {_ref(task)} was not updated.")]
    lines.extend(_changed_body(task, payload, current))
    lines.append(f"  full_id: {tid}")
    return "\n".join(lines)


def _changed_body(
    task: dict[str, Any], payload: dict[str, Any], current: dict[str, Any]
) -> list[str]:
    """What changed on the card of one task: the lines after the head of a
    changed-since answer. `update_task` (HRD-10a) and each changed row of
    `update_tasks` (HRD-10b) give the same lines."""
    if not current:
        return ["The new values could not be read."]
    rows = _changed_rows(payload, task, current)
    if not rows:
        return ["No field on the card changed. Another part of the task changed."]
    return ["These fields on the card changed (on the card → now):", *rows]


def _versions_fact(pairs: list[tuple[str, str]]) -> str:
    """ONE card fact for the versions of many tasks (HRD-10b).

    A short hash of the sorted ``(task_id, updated_at)`` pairs: 16 hex
    characters of an 8-byte BLAKE2b digest. A change of any one version changes
    the fact.

    ⚠️ Defence in depth only, for a future grant of a card with rows. Today
    a late approve (HRD-22) and a stored call (RESUME-2a) never apply to
    `update_tasks`: a card with rows is never a PlainCard
    (`ask_tools.request_confirmation`), so a replay always shows a new card.
    The safety today comes from that rule, not from this fact. A hash, and
    not the list of stamps, so 50 rows do not put 50 timestamps in the card
    text."""
    raw = json.dumps(sorted(pairs), separators=(",", ":"))
    # An 8-byte digest is 16 hex characters, so no head slice is needed.
    return hashlib.blake2b(raw.encode("utf-8"), digest_size=8).hexdigest()


class _EditPlan:
    """What one task edit will send and show: the output of `_plan_task_edit`."""

    def __init__(self) -> None:
        #: The PATCH body.
        self.payload: dict[str, Any] = {}
        #: The values before the edit, for the card.
        self.before: dict[str, Any] = {}
        #: The card: each change by name.
        self.card: dict[str, Any] = {}
        #: The card's detail line.
        self.detail = ""
        #: The status lane of the edit, when it sets one.
        self.lane: dict[str, Any] | None = None
        #: The query parameters of the PATCH.
        self.params: dict[str, Any] = {}
        #: The include_subtasks ask, when the edit needs an answer first.
        self.question = ""


async def _plan_task_edit(
    task: dict[str, Any],
    *,
    title: str = "",
    description: str = "",
    status: str = "",
    due: str = "",
    start: str = "",
    estimate_mins: int = 0,
    tags: str = "",
    clear: str = "",
    priority: str = "",
    important: str = "",
    leveraged: str = "",
    importance: Any = None,
    type: str = "",
    fields: str = "",
    include_subtasks: str = "",
) -> _EditPlan | str:
    """Check one edit of *task* and plan it, with no write and no card: the
    plan, or the refusal text. `update_task` and `update_tasks` both call it."""
    flags = priority_fields(
        priority=priority,
        important=important,
        leveraged=leveraged,
        importance=importance,
        current=task,
    )
    if isinstance(flags, str):
        return flags
    # Every flag the member STATED, including one the task already holds.
    # `flags` drops those, and a clear of a stated flag must still be refused.
    stated = priority_fields(priority=priority, important=important, leveraged=leveraged)
    payload: dict[str, Any] = {}
    before: dict[str, Any] = {}
    if title.strip():
        payload["title"] = title.strip()
        before["title"] = task.get("title")
    if description.strip():
        payload["description"] = description.strip()
        before["description"] = (task.get("description") or "")[:200]
    lane: dict[str, Any] | None = None
    if status.strip():
        lane = await _resolve_status(
            str(task.get("project_id")), status, str(task.get("id") or ""),
        )
        payload["status_id"] = str(lane.get("id"))
    if due.strip():
        payload["due_at"] = due.strip()
        before["due_at"] = (task.get("due_at") or "")[:10]
    if start.strip():
        payload["start_date"] = _date_arg(start, "start")
        before["start_date"] = (task.get("start_date") or "")[:10]
    payload.update(flags)
    est = _int_or_none(estimate_mins)
    if est is not None:
        payload["estimate_mins"] = est
        before["estimate_mins"] = task.get("estimate_mins")
    if tags.strip():
        payload["tags"] = _split(tags)
        before["tags"] = task.get("tags")
    extra = await _edit_task_fields(
        task,
        type_name=type,
        fields=fields,
        clear_type="type" in {w.lower() for w in _split(clear)},
        lane=lane,
        include_subtasks=include_subtasks,
    )
    plan = _EditPlan()
    if extra.question:
        plan.question = extra.question
        return plan
    payload.update(extra.payload)
    taken = {**(stated if isinstance(stated, dict) else flags), **extra.payload}
    cleared = _edit_clears(clear, taken, task, before)
    if isinstance(cleared, str):
        return cleared
    # Cleared fields go FIRST in the card. The card clips its tail at 4000
    # characters, and a long description must never push "due → None" out of
    # sight: a clear is the change a member most needs to see.
    payload = {**cleared, **payload}
    if not payload:
        return "Nothing to change. Pass at least one field."
    card, detail = _edit_card(payload, before, extra, lane, task)
    if payload.get("description"):
        # A description edit tells each address that it adds (`tasks.patch_task`).
        card.update(_told(payload["description"], old=task.get("description") or ""))
    plan.card, plan.detail = card, detail
    plan.payload, plan.before, plan.lane, plan.params = payload, before, lane, extra.params
    return plan


def _edit_clears(
    clear: str, taken: dict[str, Any], task: dict[str, Any], before: dict[str, Any]
) -> dict[str, Any] | str:
    """The fields ``clear`` empties, each with its value before, or the refusal."""
    cleared = _clears(clear, _CLEAR_WORDS, taken)
    if isinstance(cleared, str):
        return cleared
    for key in cleared:
        before[key] = task.get(key)
    return cleared


def _edit_card(
    payload: dict[str, Any],
    before: dict[str, Any],
    extra: _EditFields,
    lane: dict[str, Any] | None,
    task: dict[str, Any],
) -> tuple[dict[str, Any], str]:
    """``update_task``'s card and its detail line. *before* gains the P6 lines.

    The card names a status, a type and a field by NAME, never by id, so the
    id keys of the wire body are not shown.
    """
    status_label = str(lane.get("name")) if lane else ""
    card = _priority_card(payload, before=before, task=task)
    for key in ("status_id", "type_id", "custom_fields"):
        card.pop(key, None)
        before.pop(key, None)
    if status_label:
        card["status"] = status_label
    card.update(extra.card)
    before.update(extra.before)
    detail = _ref(task) + (f" · status → {status_label}" if status_label else "")
    return card, detail


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
@agent_assignee_refusal_as_text
async def assign(task_id: str, assignees: str) -> str:
    """Set who holds a task. assignees is comma-separated: emails,
    agent:<name>, or people's names (resolved through the picker, one match
    each). This REPLACES the set; pass every holder you want to keep. An
    empty string unassigns. The card shows the old set and the new one.
    When the member then waits for that person, also call set_my_overlay with
    disposition WAITING and waiting_on, so the task is in their Waiting list.
    Assigning agent:<name> starts an agent run on the task (§6.4)."""
    tid, task = await _task(task_id)
    who = [await _resolve_assignee(a) for a in _split(assignees)]
    current = [str(a).lower() for a in task.get("assignees") or []]
    if sorted(who) == sorted(current):
        return f"{_ref(task)} already has exactly those assignees."
    agents = [a for a in who if a.startswith("agent:") and a not in current]
    shown: dict[str, Any] = {"assignees": ", ".join(who) or "(nobody)"}
    added = [a for a in who if a not in current]
    shown.update(await _join_rows(task.get("project_id"), added))
    if added and await _held_chat():
        # An assignment opens the task to its assignee (`grant_holders`).
        access = await _access_lines(str(task.get("project_id")), added)
        shown.update({k: v for k, v in access.items() if k == "gives access to"})
    context = _fields_block(shown, before={"assignees": ", ".join(current) or "(nobody)"})
    if agents:
        context += f"\nAssigning {', '.join(agents)} starts an agent run on this task."
    strangers = await _unknown_addresses([a for a in who if a not in current])
    if strangers:
        context += f"\nThe people directory does not know {data(', '.join(strangers))}."
    if not await _confirm(
        title="Change who holds this task?",
        detail=f"{_ref(task)} → {', '.join(who) or 'nobody'}",
        context=context,
    ):
        return _not_confirmed()
    await put(f"/projects/tasks/{tid}/assignees", {"assignees": who})
    task["assignees"] = who
    return "\n".join(["Assigned:", *_task_line(task)])


async def _comment_tells(tid: str, text: str) -> dict[str, Any]:
    """The ``sent to`` line of a new comment: each address that it @mentions,
    and in a held chat each person that the task already tells, because the
    comment reaches them too (``notifications.task_audience``)."""
    who = mention_targets(text)
    if await _held_chat():
        task_id = uuid_of(tid, "task_id")
        read = (await get(f"/projects/tasks/{task_id}/watchers", {"audience": "true"})) or {}
        who.extend(str(person) for person in read.get("audience") or [])
    return {"sent to": ", ".join(dict.fromkeys(who))} if who else {}


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def comment(task_id: str, body: str, reply_to: str = "") -> str:
    """Add a comment to a task's timeline, in the member's own words.
    reply_to is the id of the comment it answers (one level deep). The card
    shows the exact text that will be posted. The author can delete it
    later from the timeline."""
    text_body = str(body or "").strip()
    if not text_body:
        return "A comment needs a body."
    tid, task = await _task(task_id)
    payload: dict[str, Any] = {"body": text_body}
    if reply_to.strip():
        payload["parent_id"] = uuid_of(reply_to, "reply_to")
    if not await _confirm(
        title="Post this comment?",
        detail=f"on {_ref(task)}",
        context=_fields_block({**payload, **await _comment_tells(tid, text_body)}),
    ):
        return _not_confirmed()
    row = await post(f"/projects/tasks/{tid}/comments", payload)
    return f"Commented on {_ref(task)} (comment id {row.get('id')}).\n  full_id: {tid}"


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def add_subtasks(task_id: str, titles: str) -> str:
    """Break a task into steps. titles is one subtask per line, or
    comma-separated. ONE card lists every subtask; the member approves the
    batch once. Each subtask lands in the parent's project, in the parent's
    status when that status is open, else in the project's first status.
    The receipt names the status. Archive undoes any of them."""
    tid, parent = await _task(task_id)
    pid = str(parent.get("project_id"))
    raw = str(titles or "")
    parts = [p.strip() for p in (raw.split("\n") if "\n" in raw else raw.split(",")) if p.strip()]
    if not parts:
        return "Give at least one subtask title."
    if len(parts) > MAX_BATCH:
        return f"That is {len(parts)} subtasks. The limit for one card is {MAX_BATCH}."
    if not await _confirm(
        title=f"Add {len(parts)} subtask{'s' if len(parts) != 1 else ''}?",
        detail=f"under {_ref(parent)}",
        context=_fields_block({f"{i + 1}": t for i, t in enumerate(parts)}),
    ):
        return _not_confirmed()
    # No status is sent: the gateway puts each step in the parent's lane
    # when that lane is open (`core.parent_lane_status`, D-PM-38).
    rows = [
        await post(
            "/projects/tasks", {"project_id": pid, "title": title, "parent_task_id": tid}
        )
        for title in parts
    ]
    lane = await _lane_name(pid, rows[0].get("status_id"))
    # The parent's id FIRST: the receipt card opens the first `full_id`,
    # and its heading names the parent (H-162). The heading also names the
    # lane the steps landed in, as every status receipt does (D79).
    head = f"Added to {data(lane)} under {_ref(parent)}:" if lane else f"Added under {_ref(parent)}:"
    out = [head, f"  full_id: {tid}"]
    for row in rows:
        out.extend(_task_line(row, lane))
    return "\n".join(out)


async def _lane_name(project_id: str, status_id: Any) -> str:
    """The name of the lane a new row landed in, or ``""``.

    Read after the writes, so a failed read must not hide them: the rows
    exist, and a raised error would tell the model that nothing was written.
    """
    if not status_id:
        return ""
    try:
        rows = await _statuses_of(project_id)
    except Exception:  # a receipt detail, never a write
        return ""
    return next(
        (str(r.get("name") or "") for r in rows if str(r.get("id")) == str(status_id)),
        "",
    )


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def link_tasks(task_id: str, other_task_id: str, link_type: str = "relates_to") -> str:
    """Link two tasks. link_type is blocks (task_id blocks other_task_id),
    relates_to, or duplicates. The card names both tasks. unlink_tasks
    removes the link by its id."""
    kind = str(link_type or "relates_to").strip().lower()
    if kind not in LINK_TYPES:
        return f"link_type is one of {', '.join(LINK_TYPES)}."
    tid, task = await _task(task_id)
    oid, other = await _task(other_task_id)
    if tid == oid:
        return "A task cannot be linked to itself."
    if not await _confirm(
        title="Link these tasks?",
        detail=f"{_ref(task)} {kind.replace('_', ' ')} {_ref(other)}",
        context=_fields_block({"link_type": kind, "from": _ref(task), "to": _ref(other)}),
    ):
        return _not_confirmed()
    row = await post(
        f"/projects/tasks/{tid}/links",
        {"target_task_id": oid, "link_type": kind},
    )
    return (
        f"Linked: {_ref(task)} {kind.replace('_', ' ')} {_ref(other)} (link id {row.get('id')})."
        f"\n  full_id: {tid}"
    )


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def unlink_tasks(task_id: str, link_id: str) -> str:
    """Remove a link from a task. link_id comes from task_detail's Links
    list. The card names the task and the link."""
    tid, task = await _task(task_id)
    lid = uuid_of(link_id, "link_id")
    relations = await get(f"/projects/tasks/{tid}/relations")
    links = (relations or {}).get("links") or []
    # The relations route's row (relations.py `_row`): `link_id` is the link
    # row, `id` is the OTHER task. The first version matched on `id` and so
    # never removed a link. The test fake now carries the route's real shape.
    link = next((row for row in links if str(row.get("link_id")) == lid), None)
    if link is None:
        return f"{_ref(task)} has no link with id {lid}. task_detail lists its links."
    label = f"{link.get('direction', '')} {link.get('link_type', 'link')} {_ref(link)}"
    if not await _confirm(
        title="Remove this link?",
        detail=f"{_ref(task)}: {label}",
        context=_fields_block({"link_id": lid, "link": label}),
    ):
        return _not_confirmed()
    await delete(f"/projects/tasks/{tid}/links/{lid}")
    return f"Removed the link: {label}.\n  full_id: {tid}"


# ── SP-8a — the contract of an epic (project_management_app.md §13.3) ──────
#
# One class B tool. The route replaces the whole contract. The card shows
# only what changes: the parts that move, and one row for each check that is
# added, removed or changed. The draft lives on the card. The tool drafts 3
# checks, and the member may keep fewer or none (EM-1, D285).

#: The rules of a contract. Copies of the gateway's ``epic_contract.py``,
#: and ``test_epic_contract_r8.py`` pins each pair equal. The tool checks
#: them BEFORE the card, so a card never asks for a save that the route
#: refuses.
EPIC_MIN_CHECKS = 0
EPIC_MAX_CHECKS = 7
EPIC_RISK_TIERS: tuple[str, ...] = ("LOW", "STANDARD", "HIGH")
EPIC_MAX_CHECK_CHARS = 300
EPIC_MAX_EVIDENCE_CHARS = 1000
EPIC_MAX_OUTCOME_CHARS = 500
EPIC_MAX_OUT_OF_SCOPE_CHARS = 2000
EPIC_MAX_WORKSTREAM_CHARS = 120
EPIC_MAX_SPEC_LINK_CHARS = 500
EPIC_MAX_APPETITE_CREDITS = 1_000_000_000
EPIC_MAX_APPETITE_REVIEW_HOURS = 100_000
#: The answer while ``EPIC_CONTRACT_ORGS`` does not hold the org. The route
#: answers 404, and the tool makes no card.
EPIC_CONTRACTS_OFF = "Epic contracts are not on for this organization yet. Nothing was changed."
#: The answer of a 412: the task changed after the card was made, for
#: example an agent ticked a check. The save sends the version of the read
#: as ``If-Match``, so it never replaces a change that the card did not show.
EPIC_CONTRACT_CHANGED = (
    "The epic contract changed after this card was made, so nothing was changed. "
    "Read the task again, then set the contract."
)
#: A list mark at the start of a line of checks: "- ", "* ", "1. " or "2) ".
_CHECK_BULLET = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
#: A done mark at the start of a check: "[x] " or "[ ] ". The word "check"
#: before it is the line of task_detail, so a copied line reads right.
_CHECK_DONE = re.compile(r"^(?:check\s+)?\[([xX ])\]\s*", re.IGNORECASE)
#: Raw data and not a check: an object, a list with a quote or an object in it,
#: or one line in brackets. A text of this form that does not parse is refused:
#: with no minimum count (EM-1), it would else become one check that holds the
#: raw text, and the save would remove the saved checks. "[API] Two" is a check.
_CHECK_RAW = re.compile(r"^(?:\{|\[\s*[\"'{]|\[[^\n]*\]$)")
#: The words for "no checks": an empty text, and what ``task_detail`` prints.
#: "null" is not here. Each door refuses a null, so it removes nothing.
_NO_CHECKS: frozenset[str] = frozenset({
    "[]", "none", "(none)", "checks: (none)", "no checks", "n/a"})
_CHECK_BAD_LIST = (
    "acceptance is not a valid JSON list. Nothing was changed. "
    "Send one check on each line, or [] for no checks.")
_CHECK_NEEDS_TEXT = (
    "Each item of acceptance is a text, or an object with a text. Nothing was changed.")
#: The parts of a contract that the card names, in the order of the card.
_EPIC_PARTS: tuple[tuple[str, str], ...] = (
    ("outcome", "outcome"), ("out_of_scope", "out of scope"),
    ("risk_tier", "risk tier"), ("appetite_credits", "appetite credits"),
    ("appetite_review_hours", "appetite review hours"),
    ("workstream", "workstream"), ("spec_link", "spec link"),
)
#: The cap of each text part, with the name that a refusal uses.
_EPIC_TEXT_CAPS: tuple[tuple[str, str, int], ...] = (
    ("outcome", "outcome", EPIC_MAX_OUTCOME_CHARS),
    ("out_of_scope", "out_of_scope", EPIC_MAX_OUT_OF_SCOPE_CHARS),
    ("workstream", "workstream", EPIC_MAX_WORKSTREAM_CHARS),
    ("spec_link", "spec_link", EPIC_MAX_SPEC_LINK_CHARS),
)
#: The impact line of the card. It is a ``key: value`` row, so the card
#: client draws the body as rows (one note line at most before the rows).
_EPIC_FIRST = "This is the first contract of this epic."
_EPIC_CHANGE = "Only the rows below change. The rest of the contract stays as it is."


def _epic_items(acceptance: str) -> list[dict[str, Any]] | str:
    """The checks that the member gave: a JSON list, or one check on each
    line. A line that starts with ``[x]`` is done. An empty text, ``[]`` and
    "none" are no checks. A refusal is a string."""
    raw = str(acceptance or "").strip()
    if not raw or _CHECK_BULLET.sub("", raw, count=1).rstrip(".").casefold() in _NO_CHECKS:
        return []
    if raw.casefold() in ("null", '""', "''", "."):
        return _CHECK_BAD_LIST
    if raw.startswith("["):
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = None
        if isinstance(parsed, list):
            items: list[dict[str, Any]] = []
            for entry in parsed:
                if isinstance(entry, str):
                    items.append({"text": entry.strip()})
                elif isinstance(entry, dict) and isinstance(entry.get("text"), str):
                    item: dict[str, Any] = {"text": entry["text"].strip()}
                    if isinstance(entry.get("done"), bool):
                        item["done"] = entry["done"]
                    if isinstance(entry.get("evidence"), str):
                        item["evidence"] = entry["evidence"].strip()
                    items.append(item)
                else:
                    return _CHECK_NEEDS_TEXT
            kept = [i for i in items if i["text"]]
            # Only "[]" is no checks. Blank items, and "[ ]" (an empty done
            # mark), are a mistake and not a removal.
            return kept or _CHECK_NEEDS_TEXT
    # "[x]" alone is a mark with no words. The end of this function refuses it.
    if _CHECK_RAW.match(raw) and not _CHECK_DONE.match(raw):
        return _CHECK_BAD_LIST
    lines: list[dict[str, Any]] = []
    for line in raw.splitlines():
        text_ = _CHECK_BULLET.sub("", line, count=1).strip()
        mark = _CHECK_DONE.match(text_)
        item = {}
        if mark:
            item["done"] = mark.group(1).lower() == "x"
            text_ = text_[mark.end():].strip()
        if text_:
            lines.append({"text": text_, **item})
    # Marks with no words, such as "[x]", are a mistake too.
    return lines or _CHECK_NEEDS_TEXT


def _epic_checks(acceptance: str, stored: list[dict[str, Any]]) -> list[dict[str, Any]] | str:
    """The checks to save, or a refusal. A check with the text of a saved
    check keeps its id, and its done mark and its evidence unless the member
    set them again. So a new outcome never loses the evidence of a check."""
    items = _epic_items(acceptance)
    if isinstance(items, str):
        return items
    if not EPIC_MIN_CHECKS <= len(items) <= EPIC_MAX_CHECKS:
        return (
            milestone_words("An epic contract takes")
            + f" at most {EPIC_MAX_CHECKS} acceptance checks, and "
            f"this one has {len(items)}. Nothing was changed. Send {EPIC_MAX_CHECKS} "
            "checks or fewer, one on each line."
        )
    saved = {str(c.get("text") or "").casefold(): c for c in stored if isinstance(c, dict)}
    out: list[dict[str, Any]] = []
    for item in items:
        if len(item["text"]) > EPIC_MAX_CHECK_CHARS:
            return (f"A check is longer than {EPIC_MAX_CHECK_CHARS} characters. "
                    "Nothing was changed. Make each check one short sentence.")
        old = saved.get(item["text"].casefold()) or {}
        check: dict[str, Any] = {
            "text": item["text"],
            "done": item["done"] if "done" in item else bool(old.get("done")),
        }
        if old.get("id"):
            check["id"] = str(old["id"])
        evidence = item["evidence"] if "evidence" in item else old.get("evidence")
        if isinstance(evidence, str) and evidence.strip():
            if len(evidence.strip()) > EPIC_MAX_EVIDENCE_CHARS:
                return (f"The evidence of a check is longer than {EPIC_MAX_EVIDENCE_CHARS} "
                        "characters. Nothing was changed. Link to the evidence.")
            check["evidence"] = evidence.strip()
        out.append(check)
    texts = [c["text"].casefold() for c in out]
    if len(set(texts)) != len(texts):
        return "Two checks have the same text. Nothing was changed. Give each check its own text."
    return out


def _appetite(value: Any, name: str, cap: int) -> float | str | None:
    """A number from 0 to *cap*, ``None`` for blank, or a refusal string."""
    raw = str(value if value is not None else "").strip().replace(",", "")
    if not raw:
        return None
    try:
        number = float(raw)
    except ValueError:
        number = -1.0
    if not math.isfinite(number) or not 0 <= number <= cap:
        return f"{name} is a number from 0 to {cap:,}, such as 40. Nothing was changed."
    return number


def _epic_text(value: Any) -> str | None:
    """A stripped text part, ``None`` for blank. (``_blank`` of this module
    is another helper that answers a bool, so the name differs.)"""
    text_ = str(value or "").strip()
    return text_ or None


def _epic_number(value: Any) -> Any:
    """A number as a member reads it: 40, not 40.0."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def _epic_shown(value: Any) -> Any:
    """One part on the card: "(none)" for an empty part, a whole number with
    no ".0"."""
    if value is None or value == "":
        return "(none)"
    return _epic_number(value)


def _check_line(check: dict[str, Any]) -> str:
    line = f"{'[x]' if check.get('done') else '[ ]'} {check.get('text') or ''}"
    if check.get("evidence"):
        line += f" (evidence: {check['evidence']})"
    return line


def _epic_change_rows(
    before: dict[str, Any] | None, after: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """``(rows, before_rows)`` of the card: only what changes.

    A part that changes shows its old and new value. A first contract shows
    each part that it sets. Each check that is added, removed or changed has
    one row, and "checks unchanged" counts the rest. So a tick of one check
    makes a card of a few lines, whatever the size of the contract.
    """
    found = before or {}
    rows: dict[str, Any] = {}
    old_rows: dict[str, Any] = {}
    for part, label in _EPIC_PARTS:
        old, new = found.get(part), after.get(part)
        if before is None:
            if new not in (None, ""):
                rows[label] = _epic_shown(new)
            continue
        if _epic_shown(old) != _epic_shown(new):
            rows[label] = _epic_shown(new)
            old_rows[label] = _epic_shown(old)
    kept = {str(c.get("text") or "").casefold(): c
            for c in found.get("acceptance") or () if isinstance(c, dict)}
    seen: set[str] = set()
    added = changed = same = 0
    for check in after.get("acceptance") or ():
        key = str(check.get("text") or "").casefold()
        seen.add(key)
        old = kept.get(key)
        if old is None:
            added += 1
            rows[f"new check {added}"] = _check_line(check)
        elif _check_line(old) != _check_line(check):
            changed += 1
            rows[f"changed check {changed}"] = (
                f"{data(_check_line(old))} → {data(_check_line(check))}")
        else:
            same += 1
    removed = 0
    for key, old in kept.items():
        if key not in seen:
            removed += 1
            rows[f"removed check {removed}"] = _check_line(old)
    if before is not None and same:
        rows["checks unchanged"] = same
    return rows, old_rows


def _epic_too_long(contract: dict[str, Any]) -> str:
    """A refusal for a text part over its cap, or ``""``."""
    for part, name, cap in _EPIC_TEXT_CAPS:
        value = contract.get(part)
        if isinstance(value, str) and len(value) > cap:
            return f"{name} is longer than {cap} characters. Nothing was changed."
    return ""


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def set_epic_contract(
    task_id: str,
    acceptance: str,
    outcome: str = "",
    out_of_scope: str = "",
    risk_tier: str = "",
    appetite_credits: str = "",
    appetite_review_hours: str = "",
    workstream: str = "",
    spec_link: str = "",
) -> str:
    """Set the contract of an epic: the outcome in one sentence, 0 to 7
    acceptance checks that a reviewer can tick, what is out of scope, the
    risk tier (LOW, STANDARD or HIGH, which the lead sets), the appetite in
    credits and in review hours, the workstream and a spec link (a Knowledge
    page or a repository file). acceptance holds one check on each line, and
    a line that starts with [x] is done. An empty acceptance means no checks,
    and it removes the saved ones. The contract replaces the saved one,
    and a part left empty is cleared. So read task_detail first and send each
    part to keep. A check with the text of a saved check keeps its id, its
    done mark and its evidence. Only a task of the Epic type takes a
    contract. Draft the outcome and 3 checks for the member, who may keep
    fewer or none: the card shows what changes, and nothing is saved before
    the member approves."""
    tid, task = await _task(task_id)
    try:
        current = (await get(f"/projects/tasks/{tid}/epic-contract")) or {}
    except GatewayRefusal as exc:
        # The task was just read, so a 404 here is the flag of the org.
        if getattr(exc, "status", None) == 404:
            return milestone_words(EPIC_CONTRACTS_OFF)
        raise
    if not current.get("is_epic"):
        return (
            _ref(task) + milestone_words(
                " is not an epic, so it takes no epic contract. Nothing was "
                "changed. Make it an epic first: set its type to Epic with update_task, ")
            + f"then set the contract.\n  full_id: {tid}"
        )
    before = current.get("epic_contract") if isinstance(current.get("epic_contract"), dict) else None
    checks = _epic_checks(acceptance, list((before or {}).get("acceptance") or ()))
    if isinstance(checks, str):
        return checks
    tier = str(risk_tier or "").strip().upper()
    if tier and tier not in EPIC_RISK_TIERS:
        return "risk_tier is LOW, STANDARD or HIGH. Nothing was changed."
    credits = _appetite(appetite_credits, "appetite_credits", EPIC_MAX_APPETITE_CREDITS)
    if isinstance(credits, str):
        return credits
    hours = _appetite(appetite_review_hours, "appetite_review_hours",
                      EPIC_MAX_APPETITE_REVIEW_HOURS)
    if isinstance(hours, str):
        return hours
    contract: dict[str, Any] = {
        "outcome": _epic_text(outcome),
        "acceptance": checks,
        "out_of_scope": _epic_text(out_of_scope),
        "risk_tier": tier or None,
        "appetite_credits": credits,
        "appetite_review_hours": hours,
        "workstream": _epic_text(workstream),
        "spec_link": _epic_text(spec_link),
    }
    too_long = _epic_too_long(contract)
    if too_long:
        return too_long
    rows, old_rows = _epic_change_rows(before, contract)
    if before is not None and set(rows) <= {"checks unchanged"}:
        return (milestone_words("The epic contract of ")
                + f"{_ref(task)} already says that. Nothing was changed.")
    if before is None and not rows:
        return ("This contract has no outcome and no other part. Nothing was changed. "
                f"Send at least the outcome.\n  full_id: {tid}")
    lead = "impact: " + milestone_words(_EPIC_FIRST if before is None else _EPIC_CHANGE)
    if not await _confirm(
        title=milestone_words(
            "Save this epic contract?" if before is None else "Change this epic contract?"),
        detail=_ref(task),
        context=_fields_block(rows, before=old_rows, lead=lead),
    ):
        return _not_confirmed()
    # The version of the read rides as If-Match. A change by another writer
    # while the card waited is a 412, and the save then writes nothing.
    version = current.get("version")
    try:
        saved = (await put(
            f"/projects/tasks/{tid}/epic-contract", {"epic_contract": contract},
            headers={"If-Match": str(version)} if version else None,
        )) or {}
    except GatewayRefusal as exc:
        if getattr(exc, "status", None) == 412:
            return milestone_words(EPIC_CONTRACT_CHANGED) + f"\n  full_id: {tid}"
        raise
    changed = [str(c).removeprefix("epic_").replace("_", " ")
               for c in saved.get("changed") or () if isinstance(c, str)]
    said = f" Changed: {', '.join(changed)}." if changed else ""
    return milestone_words("Saved the epic contract of ") + f"{_ref(task)}.{said}\n  full_id: {tid}"


# ── WS-57 TR-3 — a task's URL references ────────────────────────────────────
#
# A reference is a URL on a task (`task_references.md` §6). The names stay
# clear of `link_tasks`, which links two TASKS. Both tools write through the
# TR-1 route, so the chat and a person write one path, and the gateway's
# classifier decides what the URL is.


#: A link that opens one CRM record (CRX 8a). The gateway reads it again.
_CRM_RECORD = re.compile(
    r"/crm\?(?:[^#\s]*&)?(deal|lead|contact|organization)="
    r"([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12})(?:[&#]|$)")


def _link_key(value: Any) -> str:
    """A URL in the form two writers of one link agree on: the scheme and the
    host in lower case, and no trailing slash. Anything else is kept as is,
    so a stored ``ref`` (``owner/repo#12``) or a row id still matches. A link to
    a CRM record gives its stored ``ref``, ``crm.deal:<id>`` (CRX 8a)."""
    raw = str(value or "").strip()
    crm = _CRM_RECORD.match(raw)
    if crm:
        kind = "company" if crm[1] == "organization" else crm[1]
        return f"crm.{kind}:{crm[2].lower()}"
    if "://" not in raw:
        return raw.lower()
    scheme, _, rest = raw.partition("://")
    host, slash, tail = rest.partition("/")
    return f"{scheme.lower()}://{host.lower()}{slash}{tail}".rstrip("/")


def _ref_line(row: dict[str, Any]) -> str:
    """``«metorite#927» «Fix the login» (merged)`` — how a card names a reference."""
    line = data(row.get("label") or row.get("url"))
    if row.get("title"):
        line += f" {data(row.get('title'))}"
    if row.get("state"):
        line += f" ({data(row.get('state'))})"
    return line


#: `open_world=False`, and it is the honest value: the tool posts with
#: `refresh=false`, so the route stores the link and calls nothing outside.
#: The card's next read fetches a GitHub title and state. Every Projects
#: chat tool is closed-world (`test_projects_agent_refusals.py`), so a run
#: that may not reach the outside (`no_egress`) keeps this tool too.
@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def add_task_ref(task_id: str, url: str, title: str = "") -> str:
    """Attach a URL to a task: a GitHub pull request, issue, commit, branch or
    comment, a GitLab merge request, a Google Doc, Sheet or Slides, a Figma
    file, a Notion page, a CRM record (/crm?deal=<id>), or any other http or
    https link. title is optional,
    and a GitHub pull request or issue takes its own title and state. To
    link two TASKS, use link_tasks. Adding the same link twice changes
    nothing. remove_task_ref takes a link off."""
    link = str(url or "").strip()
    if not link:
        return "Give the link to add."
    record = _CRM_RECORD.match(link)
    if not record and not link.lower().startswith(("http://", "https://")):
        return "Only http and https links can be added to a task."
    tid, task = await _task(task_id)
    if record:
        # The list says `crm` to a member who may link a record. With no `crm`,
        # the link is refused here, before a card asks for what cannot be.
        listed = await get(f"/projects/tasks/{tid}/refs", {"refresh": False})
        if not (listed or {}).get("crm"):
            return "Only http and https links can be added to a task."
    payload: dict[str, Any] = {"url": link}
    # The CRM gives a record its name, so a typed one is not sent.
    if str(title or "").strip() and not record:
        payload["title"] = str(title).strip()
    # The card's keys are product words (`cardFields.ts`): the URL shows as
    # the link. The wire carries `url`, and that is what gets written.
    shown = {"task": _ref(task), "link": link}
    if "title" in payload:
        shown["title"] = payload["title"]
    if not await _confirm(
        title="Add this link to the task?",
        detail=f"{_ref(task)}: {data(link)}",
        context=_fields_block(shown),
    ):
        return _not_confirmed()
    row = await post(f"/projects/tasks/{tid}/refs", payload, {"refresh": False})
    return (
        f"Linked {_ref_line(row)} to {_ref(task)} (ref id {row.get('id')})."
        f"\n  full_id: {tid}"
    )


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def remove_task_ref(task_id: str, url: str) -> str:
    """Take a URL reference off a task. url is the link as task_detail's
    References list shows it, or its ref id. The card names the task and the
    link. It removes the reference only, never a linked task."""
    tid, task = await _task(task_id)
    want = _link_key(url)
    if not want:
        return "Give the link to remove."
    # `refresh=false`: the stored rows, and no GitHub read (open_world=False).
    listed = await get(f"/projects/tasks/{tid}/refs", {"refresh": False})
    rows = (listed or {}).get("rows") or []
    found = [
        row for row in rows
        if want in {_link_key(row.get("url")), _link_key(row.get("ref")), _link_key(row.get("id"))}
    ]
    if not found:
        return f"{_ref(task)} has no link {data(url)}. task_detail lists its references."
    if len(found) > 1:
        return (
            f"{_ref(task)} has {len(found)} links that match {data(url)}. "
            "Give the ref id from task_detail."
        )
    row = found[0]
    rid = uuid_of(row.get("id"), "ref_id")
    if not await _confirm(
        title="Remove this link from the task?",
        detail=f"{_ref(task)}: {_ref_line(row)}",
        context=_fields_block({"task": _ref(task), "link": f"{_ref_line(row)} {data(row.get('url'))}"}),
    ):
        return _not_confirmed()
    await delete(f"/projects/tasks/{tid}/refs/{rid}")
    return f"Removed the link {_ref_line(row)} from {_ref(task)}.\n  full_id: {tid}"


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def move_task(
    task_ids: str,
    destination_project_id: str = "",
    parent_task_id: str = "",
    fields: str = "",
    include_subtasks: str = "",
) -> str:
    """Move tasks. With destination_project_id, moves the listed tasks (all
    from ONE source project, comma-separated ids) into another project: the
    server previews what carries over and what drops, the card shows that,
    and the move applies only the drops the member saw. With
    parent_task_id alone, re-parents one task under another in the same
    project. Moving back is the undo.
    fields answers the destination's REQUIRED fields, for ONE task: a JSON
    object keyed by field NAME, for example {"Cost centre": 4200}. When the
    destination requires a field the task lacks, the tool names each one.
    include_subtasks (yes or no) takes the subtasks along. When the tasks
    have subtasks and no answer is given, the tool asks first."""
    ids = [uuid_of(t, "task_id") for t in _split(task_ids)]
    if not ids:
        return "Give at least one task id."
    if destination_project_id.strip():
        move = await _plan_move(ids, destination_project_id, fields, include_subtasks)
    elif fields.strip() or include_subtasks.strip():
        return (
            "fields and include_subtasks go with destination_project_id. They are about a "
            "move into another project."
        )
    elif parent_task_id.strip():
        move = await _plan_reparent(ids, parent_task_id)
    else:
        return (
            "Pass destination_project_id to move between projects, or parent_task_id to "
            "re-parent."
        )
    if isinstance(move, str):
        return move
    if not await _confirm(title=move.title, detail=move.detail, context=move.context):
        return _not_confirmed()
    return await move.apply()


class _Move:
    """A move the member has not yet approved: its card, and the one write.

    ``path`` is the route, ``body`` its JSON. ``receipt`` turns the route's
    answer into what the member reads.
    """

    def __init__(
        self,
        title: str,
        detail: str,
        context: str,
        path: str,
        body: dict[str, Any],
        receipt: Callable[[Any], str],
        card: dict[str, Any] | None = None,
    ) -> None:
        self.title = title
        self.detail = detail
        self.context = context
        self.path = path
        self.body = body
        self.receipt = receipt
        #: The card's facts before the clip (`_move_card`). ``file_tasks``
        #: draws one row of its batch card from them.
        self.card = card or {}

    async def send(self) -> Any:
        """The one write, and the route's answer. ``file_tasks`` calls this
        for each ticked row, so a batch moves through the same write."""
        return await post(self.path, self.body)

    async def apply(self) -> str:
        return self.receipt(await self.send())


class _SubtaskQuestion(str):
    """The subtask question of :func:`_plan_move`, as text that knows it is one.

    ``move_task`` returns it as it is. ``file_tasks`` gathers every one of
    its rows into ONE question before its card (D-PM-38: ask once for a
    selection), so it needs to tell this answer from a refusal.
    """

    task: dict[str, Any]
    subtasks: int

    def __new__(cls, text: str, task: dict[str, Any], subtasks: int) -> _SubtaskQuestion:
        made = super().__new__(cls, text)
        made.task = task
        made.subtasks = subtasks
        return made


async def _plan_reparent(ids: list[str], parent_task_id: str) -> _Move | str:
    """Make one task a subtask of another, in the same project."""
    if len(ids) != 1:
        return "Re-parenting takes exactly one task id."
    tid, task = await _task(ids[0])
    parent_id, parent = await _task(parent_task_id)
    return _Move(
        title="Make this a subtask?",
        detail=f"{_ref(task)} under {_ref(parent)}",
        context=_fields_block({"task": _ref(task), "parent": _ref(parent)}),
        path=f"/projects/tasks/{tid}/move",
        body={"parent_task_id": parent_id},
        receipt=lambda row: "\n".join([f"Now a subtask of {_ref(parent)}:", *_task_line(row)]),
    )


def _move_subtask_refusal(plan: dict[str, Any], wanted: bool | None) -> str:
    """Why a move that takes its subtasks cannot run, before the card.

    The gateway refuses a move whose subtree holds a task hidden from the
    member (409), and a subtask that D62 keeps out of the destination (422).
    """
    subtasks = plan.get("subtasks") or {}
    if not wanted:
        return ""
    hidden = int(subtasks.get("hidden") or 0)
    if hidden:
        return (
            f"{hidden} subtask{'' if hidden == 1 else 's'} of these tasks "
            f"{'is' if hidden == 1 else 'are'} hidden from you, so the move cannot take "
            "them along. Pass include_subtasks=no to move only the tasks."
        )
    refused = subtasks.get("refused") or []
    if refused:
        return f"{data(refused[0].get('reason'))} Pass include_subtasks=no to move only the tasks."
    return ""


async def _required_refusal(dest: str, missing: list[str], many: bool) -> str:
    """The destination's required fields that the move does not answer.

    Each one is named with its type and its options, so the member can give
    a value in one answer, as the app's promote dialog asks for them.
    """
    rows = await _vocab(dest, "fields")
    wanted = {m.strip().lower() for m in missing}
    described = []
    for row in rows:
        if {str(row.get("name") or "").lower(), str(row.get("field_key") or "").lower()} & wanted:
            kind = str(row.get("field_type") or "text")
            options = row.get("options") or []
            hint = f"one of {', '.join(data(o) for o in options)}" if options else kind
            described.append(f"{data(row.get('name'))} ({hint})")
    names = ", ".join(described) or ", ".join(data(m) for m in missing)
    out = (
        f"The destination requires {names}, which these tasks do not carry. Ask the member "
        "for each value, then pass fields, for example "
        '{"<field name>": "<value>"}. Nothing was changed.'
    )
    if many:
        out += " fields takes one task, so move the tasks one at a time."
    return out


def _blank(value: Any) -> bool:
    """Absent, as ``custom_fields._is_blank`` judges it: ``None``, blank text,
    an empty list. ``0`` and ``False`` are answers."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    return isinstance(value, list | dict) and not value


def _unanswered(missing: list[str], card: dict[str, Any], values: dict[str, Any]) -> list[str]:
    """The required fields among *missing* that ``fields`` gives no value.

    *card* and *values* are filled in one loop (:func:`field_values`), so
    the n-th label names the n-th key. A blank answer is no answer, as the
    route's required check judges it.
    """
    given: set[str] = set()
    for label, (key, value) in zip(card, values.items(), strict=False):
        if not _blank(value):
            given |= {key.lower(), label.removeprefix("field ").lower()}
    return [m for m in missing if m.strip().lower() not in given]


async def _plan_move(
    ids: list[str], destination: str, fields: str, include_subtasks: str
) -> _Move | str:
    """The move into another project: the preview, then its card and its write."""
    if len(ids) > MAX_BATCH:
        return f"That is {len(ids)} tasks. The limit for one card is {MAX_BATCH}."
    answers = bool(str(fields or "").strip())
    if answers and len(ids) != 1:
        return (
            "fields takes one task, as the app asks for a destination's fields one task "
            "at a time. Move the tasks one by one, each with its fields."
        )
    wanted = _subtasks_wanted(include_subtasks)
    dest = uuid_of(destination, "destination_project_id")
    dest_node = await get(f"/projects/nodes/{dest}")
    stop = await space_refusal(dest, dest_node, act="moved")
    if stop:
        return stop
    # The card NAMES every task it moves (class B may list many rows),
    # so the member sees which three, not "3 tasks". Read before the
    # card, like every other row a card names.
    tasks = [(await _task(t))[1] for t in ids]
    if all(str(t.get("project_id")) == dest for t in tasks):
        return f"Those tasks are already in {data(dest_node.get('name'))}."
    # The preview WRITES NOTHING (move.py `preview_move`). It computes the
    # plan the apply will use, and it is the read that names what this
    # costs, the subtasks' cost too when they go along (D-PM-29). Two
    # refusals live in the apply alone (same-project, and a status the
    # destination lacks per task), so a 422 after the card is still possible.
    ask: dict[str, Any] = {"task_ids": ids, "destination_project_id": dest}
    if wanted:
        ask["include_subtasks"] = True
    plan = await post("/projects/tasks/move/preview", ask)
    count = int((plan.get("subtasks") or {}).get("count") or 0)
    if wanted is None and count:
        head = tasks[0] if len(tasks) == 1 else {"title": f"This selection of {len(tasks)}"}
        return _SubtaskQuestion(ask_about_subtasks(head, count, "move"), head, count)
    refused = _move_subtask_refusal(plan, wanted)
    if refused:
        return refused
    values: dict[str, Any] = {}
    field_card: dict[str, Any] = {}
    if answers:
        if not plan.get("crosses_root"):
            return (
                "This move stays inside one space, so the destination asks for no field. "
                "Move without fields, then set values with update_task fields."
            )
        values, field_card, _before = await field_values(dest, fields)
    missing = _unanswered(plan.get("required_missing") or [], field_card, values)
    if missing:
        return await _required_refusal(dest, missing, len(ids) > 1)
    card = _move_card(plan, tasks, dest_node, field_card, bool(wanted), count)
    if await _held_chat():
        # D-OP-14: a move changes who sees a row. The tasks of one call come
        # from one project (`move.shared_source`).
        card.update(await _access_lines(dest, beyond=str(tasks[0].get("project_id"))))
    drops = sorted(plan.get("drops") or [])
    if answers:
        # One task, with the answers: the promote door's route, which lands
        # the values under the destination's keys and checks each required
        # field as it lands (`tasks.move_task_in`).
        tid = uuid_of(ids[0], "task_id")
        path = f"/projects/tasks/{tid}/move"
        body: dict[str, Any] = {"project_id": dest, "custom_fields": values}
    else:
        path = "/projects/tasks/move"
        body = {"task_ids": ids, "destination_project_id": dest}
        if drops:
            # The member saw exactly these drops. The apply refuses with 409
            # if the destination changed and would now drop more (D-PM-29).
            body["accept_drops"] = True
            body["accepted_drops"] = drops
    if wanted:
        body["include_subtasks"] = True
    return _Move(
        title=f"Move {card['tasks']} task{'s' if card['tasks'] != 1 else ''}?",
        detail=f"to {card['to']}" + (f" · drops {', '.join(drops)}" if drops else ""),
        context=_fields_block(card),
        path=path,
        body=body,
        receipt=lambda result: _move_receipt(result, tasks, dest, card["to"], answers),
        card=card,
    )


def _move_card(
    plan: dict[str, Any],
    tasks: list[dict[str, Any]],
    dest_node: dict[str, Any],
    field_card: dict[str, Any],
    wanted: bool,
    count: int,
) -> dict[str, Any]:
    """The move card: the tasks, what re-points, what drops, the answers given."""
    card: dict[str, Any] = {
        "tasks": plan.get("task_count", len(tasks)),
        "to": data(dest_node.get("name")),
    }
    for i, t in enumerate(tasks):
        card[f"task {i + 1}"] = _ref(t)
    if plan.get("crosses_status_set"):
        card["statuses"] = "re-pointed to the destination's lanes by category"
    drops = sorted(plan.get("drops") or [])
    if drops:
        card["drops (values with no field in the destination)"] = ", ".join(drops)
    card.update(field_card)
    card.update(_subtask_line("move", wanted, count))
    return card


def _move_receipt(
    result: Any, tasks: list[dict[str, Any]], dest: str, where: str, one: bool
) -> str:
    """What the member reads after the move."""
    moved = 1 if one else (result.get("moved") if isinstance(result, dict) else None)
    moved = moved if isinstance(moved, int) else len(tasks)
    out = [f"Moved {moved} task{'s' if moved != 1 else ''} to {where}:"]
    for t in tasks:
        out.extend(_task_line({**t, "project_id": dest}))
    out.extend(_subtask_receipt(result, "subtasks_moved", "move"))
    return "\n".join(out)


# ── One card for many acts: filing tasks, linking tasks (2026-10-18) ────────
#
# The owner filed an inbox into seven projects. `move_task` takes ONE source
# and ONE destination per call, and each call asks its own card, so the run
# asked card after card. One late answer parked the run, and the restart read
# everything again. On 2026-10-19 the owner asked the same for links: "approve
# multiple at a time instead of doing one at a time".
#
# So a batch tool plans every act FIRST, with reads only, and shows ONE card
# with a checkbox for each act. A row that cannot run is named on the card
# and left out. One approval runs every ticked act, each through the write
# of the single tool (`_Move.send`, the link POST). The receipt names each
# act, row by row. The card, the apply and the receipt below are shared, so
# the two batch tools cannot drift apart.

#: How many plans run at once. Each plan is a few reads, and a batch of 50
#: rows should not wait for 150 reads one after the other.
_PLAN_AT_ONCE = 6

#: The answer of a card that named a row it did not offer.
FORGED_BATCH_ROWS = (
    "Refused: the card answered with a row it did not offer, so nothing was changed. "
    "Tell the member, and do not try again."
)


class _BatchRow:
    """One row of a one-card batch: a planned act, or why it cannot run.

    A subclass names the row (``ref``), says what the card row shows
    (``label``, ``hint``), and holds the one write (``send``) and its
    receipt lines (``done``).
    """

    def __init__(self, index: int) -> None:
        self.index = index
        #: Why the row cannot run. Empty for a row that is ready.
        self.why = ""

    @property
    def row_id(self) -> str:
        return f"row-{self.index}"

    @property
    def ready(self) -> bool:  # pragma: no cover — every subclass says
        raise NotImplementedError

    @property
    def ref(self) -> str:  # pragma: no cover — every subclass says
        raise NotImplementedError

    @property
    def label(self) -> str:
        return _unfence(self.ref)

    @property
    def hint(self) -> str:
        return ""

    @property
    def failed_ref(self) -> str:
        """How a failure line names the row."""
        return self.ref

    async def send(self) -> Any:  # pragma: no cover — every subclass says
        raise NotImplementedError

    def done(self, result: Any) -> list[str]:  # pragma: no cover — every subclass says
        raise NotImplementedError

    def changed_since(self, current: dict[str, Any]) -> list[str] | None:
        """The receipt lines of a row whose write met a precondition 412
        (HRD-10b): the row changed after the card, and nothing was written.
        None for a row that sent no version: the 412 is then a refusal like
        each other one."""
        return None

    def touched(self, result: Any) -> set[str]:
        """The ids of the OTHER tasks that this row's own write changed, from
        its reply (HRD-10b). Empty by default."""
        return set()

    async def after_own_write(self, touched: set[str]) -> list[str] | None:
        """Called before `send` when an earlier row of the same card changed
        other tasks (*touched*). A row on one of them can take a new version.
        It answers the `changed_since` lines when the row must not be sent, or
        None. The default does nothing."""
        return None


class _BatchWords:
    """The words of one batch tool's receipt."""

    def __init__(
        self, *, tool: str, noun: str, done: str, do: str, undone: str, maybe: str, again: str
    ) -> None:
        self.tool = tool
        #: What one row is: ``task``, ``link``.
        self.noun = noun
        #: ``Moved``, ``Made``: the head of the receipt.
        self.done = done
        #: ``move``, ``link``: "1 could not move", "2 of 3 moves failed".
        self.do = do
        #: ``not moved``, ``not linked``: the line of a row that could not run.
        self.undone = undone
        #: ``moved``, ``been made``: "1 may have moved".
        self.maybe = maybe
        #: The line that tells the model never to do a listed act twice.
        self.again = again

    def nouns(self, n: int) -> str:
        return self.noun if n == 1 else f"{self.noun}s"


class _BatchOutcome:
    """What the writes of a batch did, row by row."""

    def __init__(self) -> None:
        self.made = 0
        #: The ids of the rows whose write landed.
        self.ok: set[str] = set()
        #: The ids of the rows whose write may or may not have landed.
        self.maybe: set[str] = set()
        self.lines: list[str] = []
        self.failed: list[str] = []
        self.unknown: list[str] = []
        #: HRD-10b: how many rows changed after the card, and their lines.
        #: Nothing was written for each of them.
        self.changed = 0
        self.changed_lines: list[str] = []


def _named_refusal(exc: GatewayRefusal) -> bool:
    """A refusal that one row may carry, not one that stops the call.

    The gateway's answer (it has a status) names one task or project. A
    client refusal that an argument can fix names one row's bad value. The
    refusal with no acting member is neither: it stops the whole call, as it
    does in every other tool.
    """
    return exc.status is not None or bool(exc.fixable)


def _refusal_words(exc: GatewayRefusal) -> str:
    """Why a row cannot run, from a refusal, in words the member reads."""
    if exc.status == 404:
        return "not found, or not visible to you"
    if exc.status is not None:
        detail = getattr(exc, "detail", "")
        return f"refused ({exc.status})" + (f": {data(detail)}" if detail else "")
    return " ".join(str(exc).split())


def _unfence(text: str) -> str:
    """Member text for a card row: no guillemets, one line."""
    return " ".join(str(text).replace("«", "").replace("»", "").split())


def _row_reason(why: str) -> str:
    """A row's reason in a batch receipt. A single tool's refusal ends with
    "Nothing was changed.", which a batch row must not say of the batch."""
    return " ".join(str(why).replace("Nothing was changed.", "").split())


def _hidden(task_id: str) -> str:
    """How a card names a task the member cannot read: no title, a short id."""
    return f"a hidden task (id {data(str(task_id)[:8])})"


def _first_part(why: str) -> str:
    """A reason, without the instruction to the model that may follow it."""
    for cut in (" Ask the member", " Pass include_subtasks", " Nothing was changed"):
        if cut in why:
            why = why.split(cut, 1)[0]
    return why.rstrip()


async def _each_at_once(rows: list[Any], step: Callable[[Any], Awaitable[None]]) -> None:
    """Run *step* on every row, a few at a time. Each step is reads only."""
    gate = asyncio.Semaphore(_PLAN_AT_ONCE)

    async def one(row: Any) -> None:
        async with gate:
            await step(row)

    await asyncio.gather(*(one(r) for r in rows))


async def _ask_batch(
    title: str, detail: str, body: dict[str, Any], ready: list[_BatchRow], note: str = ""
) -> tuple[list[_BatchRow], list[_BatchRow]] | str:
    """ONE card with a checkbox for each ready row: ``(chosen, left)``, or
    the answer for a card the member declined or that answered a forged row.
    ``note`` is one plain sentence after the body, drawn as prose."""
    context = _fields_block(body)
    if note:
        context = "\n".join([context, note])
    ticked = await _confirm(
        title=title,
        detail=detail,
        context=context,
        rows=[{"id": r.row_id, "label": r.label, "hint": r.hint, "checked": True} for r in ready],
    )
    # The card answers with the ticked ids. `request_confirmation` already
    # refuses an id it did not offer. This checks again, so a door that
    # answers anything else writes nothing.
    if not isinstance(ticked, frozenset) or not ticked:
        return _not_confirmed()
    if not ticked <= {r.row_id for r in ready}:
        return FORGED_BATCH_ROWS
    return [r for r in ready if r.row_id in ticked], [r for r in ready if r.row_id not in ticked]


async def _apply_batch(chosen: list[_BatchRow]) -> _BatchOutcome:
    """One write per ticked row, in card order.

    A row that fails does not stop the next row, and nothing raises after the
    first write: a raise reads to the model as "Function failed", and the
    model would then do the acts again.
    """
    out = _BatchOutcome()
    #: HRD-10b: the tasks that the member's own earlier rows of this card
    #: changed (a parent with include_subtasks closes its open subtasks).
    #: Only a row on one of them gets `after_own_write`. Each other row keeps
    #: the version of the card.
    touched: set[str] = set()
    for r in chosen:
        if touched:
            changed = await r.after_own_write(touched)
            if changed is not None:
                out.changed += 1
                out.changed_lines.extend(changed)
                continue
        try:
            result = await r.send()
        except Exception as exc:  # each row ends in the receipt, never in a raise
            # HRD-10b: a row that sent its version and met a 412 changed after
            # the card. Nothing was written, and the row is never sent again.
            changed = (
                r.changed_since(exc.current) if isinstance(exc, PreconditionFailed) else None
            )
            if changed is not None:
                out.changed += 1
                out.changed_lines.extend(changed)
                continue
            if isinstance(exc, GatewayRefusal):
                out.failed.append(f"failed: row {r.index} {r.failed_ref} {_refusal_words(exc)}.")
            else:
                out.maybe.add(r.row_id)
                out.unknown.append(
                    f"unknown: row {r.index} {r.failed_ref}: the write failed "
                    f"({type(exc).__name__}), so it may or may not have happened. Read "
                    "task_detail before a retry."
                )
            continue
        out.made += 1
        out.ok.add(r.row_id)
        out.lines.extend(r.done(result))
        touched |= r.touched(result)
    return out


def _batch_receipt(
    words: _BatchWords,
    head_all: str,
    out: _BatchOutcome,
    chosen: list[_BatchRow],
    left: list[_BatchRow],
    stuck: list[_BatchRow],
) -> str:
    """What the member reads: a count, a row per act done, and a line for
    each row that was not done, with why."""
    made = out.made
    asked = len(chosen) + len(left) + len(stuck)
    if made == asked:
        head = head_all
    else:
        parts = [
            f"{words.done} {made} of {asked} {words.nouns(asked)}."
            if made
            else f"No {words.noun} of the {asked} is known to be done."
        ]
        if stuck:
            parts.append(f"{len(stuck)} could not {words.do}.")
        if left:
            parts.append(f"{len(left)} {'was' if len(left) == 1 else 'were'} unticked.")
        if out.unknown:
            parts.append(f"{len(out.unknown)} may have {words.maybe}: read the task before a retry.")
        if out.failed:
            parts.append(f"{len(out.failed)} {'was' if len(out.failed) == 1 else 'were'} refused.")
        if out.changed:
            parts.append(f"{out.changed} changed after the card.")
        head = " ".join(parts)
    lines = [head, *out.lines, *out.failed, *out.unknown]
    if out.changed and not made and not out.failed and not out.unknown:
        # HRD-10b: no write landed, and each row that was sent changed after
        # the card. The HRD-7 text comes first, so the chat draws the outcome
        # of `update_task` for the same case. In each other case the receipt
        # holds NO HRD-7 sentence: the chat shows the receipt to the member
        # as plain notes, and "nothing was done" would be false there. The
        # line of each changed row says what happened.
        lines.insert(0, _changed_head(words, out.changed))
    if out.failed or out.unknown:
        lines.append(
            f"stopped: {len(out.failed) + len(out.unknown)} of {len(chosen)} "
            f"{words.do}{'' if len(chosen) == 1 else 's'} failed."
        )
    if made:
        lines.append(
            f"The {made} {words.nouns(made)} listed above {words.again}. To retry a row that "
            f"was {words.undone}, fix it and call {words.tool} with that row only."
        )
    lines.extend(f"{words.undone}: row {r.index} {r.ref}: {_row_reason(r.why)}" for r in stuck)
    lines.extend(out.changed_lines)
    lines.extend(f"left out: row {r.index} {r.ref}, unticked on the card." for r in left)
    return "\n".join(lines)


def _changed_head(words: _BatchWords, n: int) -> str:
    """The HRD-7 "Changed since the card" text for *n* rows of a batch, or
    ``""`` when no row changed (HRD-10b)."""
    if not n:
        return ""
    from acb_skills.ask_tools import CARD_CHANGED_SINCE, card_outcome_text

    act = (
        f"The {words.noun} below was {words.undone}."
        if n == 1
        else f"The {n} {words.nouns(n)} below were {words.undone}."
    )
    return card_outcome_text(CARD_CHANGED_SINCE, act)


def _json_rows(
    raw: str, keys: tuple[str, ...], fmt: str, tool: str
) -> list[dict[str, Any]] | str:
    """The rows of a batch argument, or the refusal that names the bad row."""
    try:
        parsed = json.loads(str(raw or "").strip())
    except ValueError:
        return fmt
    if not isinstance(parsed, list) or not parsed:
        return fmt
    if len(parsed) > MAX_BATCH:
        return f"That is {len(parsed)} rows. The limit for one card is {MAX_BATCH}."
    for i, item in enumerate(parsed, start=1):
        if not isinstance(item, dict):
            return f"Row {i} is not an object. {fmt}"
        unknown = sorted(set(item) - set(keys))
        if unknown:
            return (
                f"Row {i} has a key that {tool} does not take: {', '.join(unknown)}. "
                f"The keys are {', '.join(keys)}. Nothing was changed."
            )
    return parsed


# ── file_tasks: several tasks into their projects ───────────────────────────

#: The keys of one `file_tasks` row.
FILE_ROW_KEYS = ("task_id", "destination_project_id", "fields")

FILE_FORMAT = (
    'moves is a JSON list with one object per task, for example [{"task_id": "<full_id>", '
    '"destination_project_id": "<full_id>"}]. A row may add fields, a JSON object keyed '
    "by field NAME, for a required field of the destination."
)

FILE_WORDS = _BatchWords(
    tool="file_tasks",
    noun="task",
    done="Moved",
    do="move",
    undone="not moved",
    maybe="moved",
    again="moved. Do not move them again",
)


class _FileRow(_BatchRow):
    """One row of a `file_tasks` call, from the parse to the receipt."""

    def __init__(self, index: int, task_id: str, dest: str, fields: str) -> None:
        super().__init__(index)
        self.task_id = task_id
        self.dest = dest
        self.fields = fields
        #: The task as the gateway shows it to the member, once read.
        self.task: dict[str, Any] = {}
        #: The destination's name, once read.
        self.where = ""
        #: The planned move, once planned.
        self.move: _Move | None = None
        #: The subtask question of `_plan_move`, when the task has subtasks
        #: and the call gave no answer.
        self.question: _SubtaskQuestion | None = None
        #: The row whose task is an ancestor of this one and takes its
        #: subtasks along. This row then moves with it, never on its own.
        self.carrier: _FileRow | None = None
        #: A fact for the card row that the plan of `move_task` does not give.
        self.note = ""

    @property
    def ready(self) -> bool:
        return self.move is not None and self.carrier is None

    @property
    def ref(self) -> str:
        """How the card and the receipt name the task. A task the member
        cannot see has no title to show, so its id names it."""
        return _ref(self.task) if self.task else _hidden(self.task_id)

    @property
    def failed_ref(self) -> str:
        return f"{self.ref} to {data(self.where)}"

    @property
    def hint(self) -> str:
        """Where the task goes, and what the move costs: `move_task`'s card."""
        facts: list[str] = []
        for key, value in (self.move.card if self.move else {}).items():
            if key == "tasks" or key.startswith("task "):
                continue
            if key == "to":
                facts.append(f"to {value}")
            elif key.startswith("drops"):
                facts.append(f"drops {value} (no field for it there)")
            elif key == "statuses":
                facts.append("lanes re-pointed by category")
            elif key == "subtasks":
                facts.append(str(value))
            else:
                facts.append(f"{key}: {value}")
        if self.note:
            facts.append(self.note)
        return _unfence(" · ".join(facts))

    async def send(self) -> Any:
        assert self.move is not None
        return await self.move.send()

    def done(self, result: Any) -> list[str]:
        lines = _task_line({**self.task, "project_id": self.dest, "project_name": self.where})
        carried = result.get("subtasks_moved") if isinstance(result, dict) else None
        if isinstance(carried, int) and carried:
            lines.append(f"subtasks moved with {self.ref}: {carried}")
        return lines


def _file_rows(moves: str) -> list[_FileRow] | str:
    """The rows of ``moves``, or the refusal that names the bad row."""
    parsed = _json_rows(moves, FILE_ROW_KEYS, FILE_FORMAT, "file_tasks")
    if isinstance(parsed, str):
        return parsed
    rows: list[_FileRow] = []
    seen: dict[str, int] = {}
    for i, item in enumerate(parsed, start=1):
        try:
            tid = uuid_of(item.get("task_id"), f"Row {i}: task_id")
            dest = uuid_of(item.get("destination_project_id"), f"Row {i}: destination_project_id")
        except GatewayRefusal as exc:
            return f"{exc} Nothing was changed."
        if tid in seen:
            return (
                f"Rows {seen[tid]} and {i} name the same task. Give each task one "
                "destination. Nothing was changed."
            )
        seen[tid] = i
        rows.append(_FileRow(i, tid, dest, _row_fields(item.get("fields"))))
    return rows


def _row_fields(raw: Any) -> str:
    """A row's ``fields`` as `_plan_move` takes it. An empty object or blank
    text is NO answer: `_plan_move` reads any text as one, and would then
    refuse a move inside one space or take the one-task route."""
    if isinstance(raw, dict):
        return json.dumps(raw) if raw else ""
    text = str(raw or "").strip()
    try:
        parsed = json.loads(text) if text else None
    except ValueError:
        return text  # `_plan_move` refuses it with the format, by row
    return "" if parsed in (None, {}, "") else text


async def _file_destinations(rows: list[_FileRow]) -> None:
    """Read each destination once, and mark the rows that cannot land there.

    A project the member cannot see, an archived project and a folder are
    named on the card and left out. The read is the member's own: the route
    answers 404 for a project the member may not see (R5).
    """
    for dest in dict.fromkeys(r.dest for r in rows):
        why, name = "", ""
        pid = uuid_of(dest, "destination_project_id")
        try:
            node = await get(f"/projects/nodes/{pid}")
        except GatewayRefusal as exc:
            if not _named_refusal(exc):
                raise
            why = f"the destination (id {data(dest[:8])}) is {_refusal_words(exc)}"
        else:
            name = str(node.get("name") or "")
            if node.get("archived_at") or node.get("archived"):
                why = f"{data(name)} is archived. Restore it first, or pick another project"
            elif node.get("kind") == "folder":
                why = f"{data(name)} is a folder. A folder holds projects, not tasks"
            elif is_team_space(node):
                why = (
                    f"{data(name)} is a space. A space holds projects, not tasks. "
                    "Pick a project inside it"
                )
        for r in rows:
            if r.dest == dest:
                r.where = name
                r.why = why


async def _file_plan(row: _FileRow, include_subtasks: str) -> None:
    """Plan one row through `_plan_move`, the planner of `move_task`.

    The task is read first, so the card names it by its number and title,
    even when its destination already ruled the row out.
    """
    try:
        row.task = (await _task(row.task_id))[1]
        if row.why:
            return
        planned = await _plan_move([row.task_id], row.dest, row.fields, include_subtasks)
    except GatewayRefusal as exc:
        if not _named_refusal(exc):
            raise
        row.why = _refusal_words(exc)
        return
    if isinstance(planned, _Move):
        row.move = planned
    elif isinstance(planned, _SubtaskQuestion):
        row.question, row.why = planned, str(planned)
    elif planned.startswith("Those tasks are already in"):
        row.why = f"already in {data(row.where)}"
    else:
        row.why = _row_reason(planned)


#: The card's one sentence when a subtask row rides with its parent's row.
RIDER_NOTE = (
    "A subtask here moves with its parent. To keep it behind, ask to move the parent "
    "without its subtasks."
)

#: How far up the tree the family check walks. A deeper tree is a fault.
_ANCESTOR_STEPS = 8


async def _file_family(rows: list[_FileRow], wanted: bool | None) -> None:
    """A row whose task sits under the task of another row.

    With ``include_subtasks=yes``, the move of the ancestor takes the whole
    subtree along (`move.py`, `movable_subtree`). A row of its own for the
    subtask would then race the ancestor's move, and the order of the writes
    would decide where it lands. So the row rides with its TOPMOST planned
    ancestor: the card says so, and the receipt reports it from the
    ancestor's write. With ``no``, both rows move on their own, and the
    subtask keeps its parent across projects, as the route leaves it.
    """
    planned = {r.task_id: r for r in rows if r.move is not None}
    known = {r.task_id: r.task for r in rows if r.task}

    async def parent_of(task_id: str) -> str:
        task = known.get(task_id)
        if task is None:
            try:
                task = (await _task(task_id))[1]
            except GatewayRefusal as exc:
                if not _named_refusal(exc):
                    raise
                return ""
            known[task_id] = task
        return str(task.get("parent_task_id") or "")

    for r in rows:
        if not r.task:
            continue
        top: _FileRow | None = None
        nearest: _FileRow | None = None
        step = str(r.task.get("parent_task_id") or "")
        for _ in range(_ANCESTOR_STEPS):
            if not step or step == r.task_id:
                break
            if step in planned:
                top = planned[step]
                nearest = nearest or top
            step = await parent_of(step)
        if top is None or nearest is None:
            continue
        if wanted:
            r.carrier = top
        elif r.move is not None:
            r.note = f"stays a subtask of {nearest.ref}"


def _rider_lines(riders: list[_FileRow], out: _BatchOutcome) -> list[str]:
    """The receipt line of each row that moves with its ancestor."""
    lines = []
    for r in riders:
        top = r.carrier
        if top is not None and top.row_id in out.ok:
            lines.append(
                f"moved with its parent: row {r.index} {r.ref}, with {top.ref} "
                f"to {data(top.where)}."
            )
        elif top is not None and top.row_id in out.maybe:
            lines.append(
                f"unknown: row {r.index} {r.ref} may or may not have moved with {top.ref}, "
                "because the write of that row may or may not have landed. Read task_detail "
                "before a retry."
            )
        elif top is not None:
            lines.append(
                f"not moved: row {r.index} {r.ref}: it was to move with {top.ref}, "
                "which did not move."
            )
    return lines


def _file_card(
    movable: list[_FileRow], stuck: list[_FileRow], riders: list[_FileRow]
) -> dict[str, Any]:
    """The card body: each destination, each task that moves with its parent,
    and each task that cannot move, named, with why.

    It holds no count: the rows are the checkboxes, and a count goes stale
    when the member unticks one (PR #691). A row's hint carries its drops.
    """
    card: dict[str, Any] = {}
    for n, dest in enumerate(dict.fromkeys(r.dest for r in movable), start=1):
        card[f"destination {n}"] = data(next(r.where for r in movable if r.dest == dest))
    for n, r in enumerate(riders, start=1):
        top = r.carrier
        if top is not None:
            line = f"{r.ref}: moves with {top.ref} to {data(top.where)}"
            if r.dest != top.dest:
                # The row asked for another project, and the parent's move wins.
                line += f" (not to {data(r.where)})" if r.where else " (not to its own row's project)"
            card[f"with parent {n}"] = line
    for n, r in enumerate(stuck, start=1):
        card[f"cannot move {n}"] = f"{r.ref}: {_first_part(r.why)}"
    return card


def _ask_subtasks_once(rows: list[_FileRow]) -> str:
    """D-PM-38 for a selection: ONE question, before any card."""
    named = "; ".join(
        f"{_ref(r.task)} has {_subtasks_phrase(r.question.subtasks, 'move')}"
        for r in rows
        if r.question is not None
    )
    return (
        f"{named}. Ask the member once: move the subtasks too, or only the tasks? In the "
        "app, the default is: they go with it. Then call file_tasks again with every row "
        "and include_subtasks=yes or include_subtasks=no. Nothing was changed."
    )


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def file_tasks(moves: str, include_subtasks: str = "") -> str:
    """File several tasks into their projects with ONE approval, for example
    an inbox into the right projects. Use it for 2 or more tasks, even when
    they go to different projects or come from different projects. Never
    call move_task once for each task. moves is a JSON list with one object
    per task: {"task_id": "<full_id>", "destination_project_id": "<full_id>"},
    and fields (optional) answers that destination's REQUIRED fields for that
    task, keyed by field NAME. The tool plans every move first, as move_task
    does: what carries over, what drops, and which required field a task
    lacks. A task that cannot move (a required field it lacks, a project not
    visible to you, an archived project, a task already there) is named on the
    card and left out. The member sees ONE card with a checkbox for each
    task, unticks a wrong one, and approves once. include_subtasks (yes or
    no) is for every task: when a task has subtasks and no answer is given,
    the tool asks once, before the card. The receipt names each task moved
    and each one that was not, with why. Never move a task again that the
    receipt lists. Moving back is the undo."""
    rows = _file_rows(moves)
    if isinstance(rows, str):
        return rows
    wanted = _subtasks_wanted(include_subtasks)  # refuses a value that is not yes or no
    await _file_destinations(rows)

    async def plan(row: _FileRow) -> None:
        await _file_plan(row, include_subtasks)

    await _each_at_once(rows, plan)
    if any(r.question is not None for r in rows):
        return _ask_subtasks_once(rows)
    await _file_family(rows, wanted)
    # Grouped by destination, in the order the member gave them.
    order = list(dict.fromkeys(r.dest for r in rows))
    movable = sorted((r for r in rows if r.ready), key=lambda r: (order.index(r.dest), r.index))
    riders = [r for r in rows if r.carrier is not None]
    stuck = [r for r in rows if not r.ready and r.carrier is None]
    if not movable:
        return "\n".join(
            ["No task of these can move. Nothing was changed."]
            + [f"not moved: row {r.index} {r.ref}: {_row_reason(r.why)}" for r in stuck]
        )
    asked = await _ask_batch(
        "Move these tasks into their projects?",
        "one approval for every move · untick a task to leave it out",
        _file_card(movable, stuck, riders),
        list(movable),
        RIDER_NOTE if riders else "",
    )
    if isinstance(asked, str):
        return asked
    chosen, left = asked
    out = await _apply_batch(chosen)
    done_places = len({r.dest for r in chosen if isinstance(r, _FileRow)})
    head = (
        f"Moved {out.made} task{'s' if out.made != 1 else ''} into {done_places} "
        f"project{'s' if done_places != 1 else ''}:"
    )
    receipt = _batch_receipt(FILE_WORDS, head, out, chosen, left, list(stuck))
    return "\n".join([receipt, *_rider_lines(riders, out)])


# ── link_tasks_batch: several links between tasks ───────────────────────────

#: The keys of one `link_tasks_batch` row.
LINK_ROW_KEYS = ("from_task_id", "to_task_id", "type")

LINK_FORMAT = (
    'links is a JSON list with one object per link, for example [{"from_task_id": '
    '"<full_id>", "to_task_id": "<full_id>", "type": "blocks"}]. type is blocks (the '
    "first task blocks the second), relates_to or duplicates, and relates_to when left out."
)

LINK_WORDS = _BatchWords(
    tool="link_tasks_batch",
    noun="link",
    done="Made",
    do="link",
    undone="not linked",
    maybe="been made",
    again="exist. Do not link them again",
)

#: How a card and a receipt say each link type.
_LINK_VERB = {"blocks": "blocks", "relates_to": "relates to", "duplicates": "duplicates"}


class _LinkRow(_BatchRow):
    """One row of a `link_tasks_batch` call."""

    def __init__(self, index: int, source: str, target: str, kind: str) -> None:
        super().__init__(index)
        self.source = source
        self.target = target
        self.kind = kind
        self.src: dict[str, Any] = {}
        self.dst: dict[str, Any] = {}

    @property
    def ready(self) -> bool:
        return not self.why and bool(self.src) and bool(self.dst)

    @property
    def ref(self) -> str:
        a = _ref(self.src) if self.src else _hidden(self.source)
        b = _ref(self.dst) if self.dst else _hidden(self.target)
        return f"{a} {_LINK_VERB[self.kind]} {b}"

    @property
    def hint(self) -> str:
        if self.kind == "blocks":
            return _unfence(f"{_ref(self.dst)} waits until {_ref(self.src)} is done")
        if self.kind == "duplicates":
            return _unfence(f"{_ref(self.src)} is a copy of {_ref(self.dst)}")
        return "related tasks, with no order between them"

    async def send(self) -> Any:
        sid = uuid_of(self.source, "from_task_id")
        tid = uuid_of(self.target, "to_task_id")
        return await post(
            f"/projects/tasks/{sid}/links", {"target_task_id": tid, "link_type": self.kind}
        )

    def done(self, result: Any) -> list[str]:
        del result
        return [
            f"- {_ref(self.src)} · {_LINK_VERB[self.kind]} {_ref(self.dst)}",
            f"  full_id: {self.source}",
        ]


def _link_rows(links: str) -> list[_LinkRow] | str:
    """The rows of ``links``, or the refusal that names the bad row."""
    parsed = _json_rows(links, LINK_ROW_KEYS, LINK_FORMAT, "link_tasks_batch")
    if isinstance(parsed, str):
        return parsed
    rows: list[_LinkRow] = []
    seen: dict[tuple[str, ...], int] = {}
    for i, item in enumerate(parsed, start=1):
        kind = str(item.get("type") or "relates_to").strip().lower()
        if kind not in LINK_TYPES:
            return f"Row {i}: type is one of {', '.join(LINK_TYPES)}. Nothing was changed."
        try:
            source = uuid_of(item.get("from_task_id"), f"Row {i}: from_task_id")
            target = uuid_of(item.get("to_task_id"), f"Row {i}: to_task_id")
        except GatewayRefusal as exc:
            return f"{exc} Nothing was changed."
        # `relates_to` reads both ways, so A-B and B-A are one link.
        ends = tuple(sorted((source, target))) if kind == "relates_to" else (source, target)
        key = (*ends, kind)
        if key in seen:
            return f"Rows {seen[key]} and {i} name the same link. Nothing was changed."
        seen[key] = i
        row = _LinkRow(i, source, target, kind)
        if source == target:
            row.why = "a task cannot be linked to itself"
        rows.append(row)
    return rows


def _waits_on(edges: dict[str, set[str]], start: str, goal: str) -> bool:
    """Does *start* reach *goal* along the ``blocks`` edges the tool knows?"""
    seen, frontier = {start}, [start]
    while frontier:
        node = frontier.pop()
        for nxt in edges.get(node, ()):
            if nxt == goal:
                return True
            if nxt not in seen:
                seen.add(nxt)
                frontier.append(nxt)
    return False


async def _link_plan(rows: list[_LinkRow]) -> None:
    """Read every task and its links, then mark each row that cannot link.

    A task the member cannot see (the route's own 404, R5), a link that
    exists already, and a ``blocks`` link that would close a loop are named
    on the card and left out. The loop check knows the batch's own links and
    one step of the links that exist. The route checks the whole chain again
    at the write, and a refusal there is a row of the receipt.
    """
    ids = list(dict.fromkeys(t for r in rows for t in (r.source, r.target)))
    tasks: dict[str, dict[str, Any]] = {}
    hidden: dict[str, str] = {}
    links: dict[str, list[dict[str, Any]]] = {}

    async def read(task_id: str) -> None:
        try:
            tid, task = await _task(task_id)
            tasks[task_id] = task
            links[task_id] = ((await get(f"/projects/tasks/{tid}/relations")) or {}).get(
                "links"
            ) or []
        except GatewayRefusal as exc:
            if not _named_refusal(exc):
                raise
            hidden[task_id] = _refusal_words(exc)

    await _each_at_once(ids, read)
    # The `blocks` edges that exist, as the relations route lists them.
    edges: dict[str, set[str]] = {}
    for task_id, rels in links.items():
        for link in rels:
            if link.get("link_type") != "blocks":
                continue
            other = str(link.get("id") or "")
            pair = (task_id, other) if link.get("direction") == "outgoing" else (other, task_id)
            edges.setdefault(pair[0], set()).add(pair[1])
    for r in rows:
        r.src, r.dst = tasks.get(r.source, {}), tasks.get(r.target, {})
        if r.why:
            continue
        gone = [t for t in (r.source, r.target) if t in hidden]
        if gone:
            r.why = f"task id {data(gone[0][:8])} is {hidden[gone[0]]}"
            continue
        if _link_exists(links.get(r.source, []), r):
            r.why = "they are linked like this already"
            continue
        if r.kind == "blocks":
            if _waits_on(edges, r.target, r.source):
                r.why = (
                    f"that would make a loop: {_ref(r.src)} already waits on {_ref(r.dst)}, "
                    "so neither could ever finish"
                )
                continue
            edges.setdefault(r.source, set()).add(r.target)


def _link_exists(rels: list[dict[str, Any]], row: _LinkRow) -> bool:
    """Is this link on the source already? ``relates_to`` reads both ways."""
    for link in rels:
        if str(link.get("id")) != row.target or link.get("link_type") != row.kind:
            continue
        if link.get("direction") == "outgoing" or row.kind == "relates_to":
            return True
    return False


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def link_tasks_batch(links: str) -> str:
    """Link many pairs of tasks with ONE approval. Use it for 3 or more
    links. For 1 or 2 links, use link_tasks. links is a JSON list with one
    object per link: {"from_task_id": "<full_id>", "to_task_id": "<full_id>",
    "type": "blocks"}. type is blocks (from blocks to: to waits until from is
    done), relates_to, or duplicates, and relates_to when left out. The tool
    checks every link first: a task not visible to you, a link that exists
    already, and a blocks link that would make a loop are named on the card
    and left out. The member sees ONE card with a checkbox for each link,
    unticks a wrong one, and approves once. The receipt names each link made
    and each one that was not, with why. Never make a link again that the
    receipt lists. unlink_tasks removes a link."""
    rows = _link_rows(links)
    if isinstance(rows, str):
        return rows
    await _link_plan(rows)
    ready = [r for r in rows if r.ready]
    stuck = [r for r in rows if not r.ready]
    if not ready:
        return "\n".join(
            ["No link of these can be made. Nothing was changed."]
            + [f"not linked: row {r.index} {r.ref}: {r.why}" for r in stuck]
        )
    body = {f"cannot link {k}": f"{r.ref}: {r.why}" for k, r in enumerate(stuck, start=1)}
    # No count on the card: a count goes stale when the member unticks a row.
    more = " and the links below" if len(ready) > 1 else ""
    asked = await _ask_batch(
        "Make these links between tasks?",
        f"{ready[0].ref}{more} · untick a link to leave it out",
        body,
        list(ready),
    )
    if isinstance(asked, str):
        return asked
    chosen, left = asked
    out = await _apply_batch(chosen)
    head = f"Made {out.made} link{'s' if out.made != 1 else ''}:"
    return _batch_receipt(LINK_WORDS, head, out, chosen, left, list(stuck))


# ── update_tasks: several edits, a different change for each task ───────────

#: The keys of one `update_tasks` row: `update_task`'s own arguments.
UPDATE_ROW_KEYS = (
    "task_id",
    "title",
    "description",
    "status",
    "due",
    "start",
    "estimate_mins",
    "tags",
    "clear",
    "priority",
    "important",
    "leveraged",
    "type",
    "fields",
    "include_subtasks",
)

UPDATE_FORMAT = (
    'changes is a JSON list with one object per task, for example [{"task_id": '
    '"<full_id>", "due": "2026-03-01"}, {"task_id": "<full_id>", "status": "Done"}]. '
    "A row takes the arguments of update_task."
)

UPDATE_WORDS = _BatchWords(
    tool="update_tasks",
    noun="task",
    done="Changed",
    do="change",
    undone="not changed",
    maybe="changed",
    again="changed. Do not change them again",
)


def _update_arg(key: str, value: Any) -> Any:
    """One row value as `update_task` takes it. A list joins with commas
    and an object is JSON, so a model may send either shape."""
    if value is None:
        return 0 if key == "estimate_mins" else ""
    if isinstance(value, (list, tuple)):
        return ",".join(str(v) for v in value)
    if isinstance(value, dict):
        return json.dumps(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    return value if key == "estimate_mins" else str(value)


#: The order of a row's hint after the status and its subtasks line.
_UPDATE_HINT_ORDER = (
    "due_at", "start_date", "estimate_mins", "type", "priority", "important", "leveraged", "tags",
)
#: A date at the start of a value: ``2026-03-03`` or ``2026-03-03T…``.
_ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}(?:$|T)")


def _hint_value(key: str, value: Any) -> str:
    """A value of a row hint, in the words of the single-task card: "none"
    for an empty value, a list as a comma list, and an estimate in hours and
    minutes."""
    if value is None or value == "":
        return "none"
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value) or "none"
    if key in ("due_at", "start_date") and isinstance(value, str) and _ISO_DAY.match(value):
        day = date.fromisoformat(value.split("T", 1)[0])
        return f"{day.day} {day:%b} {day.year}"
    if key == "estimate_mins" and isinstance(value, int) and not isinstance(value, bool):
        hours, mins = divmod(value, 60)
        return " ".join(p for p in (f"{hours}h" if hours else "", f"{mins}m" if mins else "") if p) or "0m"
    return str(value)


#: The words of the single-task card for a hint key.
_UPDATE_HINT_LABEL = {"due_at": "due", "start_date": "start", "estimate_mins": "estimate"}


class _UpdateRow(_BatchRow):
    """One row of an `update_tasks` call: one `update_task`, planned by
    `_plan_task_edit` and sent on the route of `update_task`."""

    def __init__(self, index: int, task_id: str, args: dict[str, Any]) -> None:
        super().__init__(index)
        self.task_id = task_id
        self.args = args
        self.task: dict[str, Any] = {}
        self.plan: _EditPlan | None = None
        #: HRD-10b: the ``If-Match`` token of the read that the card shows
        #: (`_card_version`), or ``""`` when the flag is off.
        self.version = ""

    @property
    def ready(self) -> bool:
        return not self.why and self.plan is not None

    @property
    def ref(self) -> str:
        return _ref(self.task) if self.task else _hidden(self.task_id)

    @property
    def hint(self) -> str:
        """What the row changes, as before → after. The facts with the most
        effect come first, and the text of a title or description comes last.
        The hint is never cut: a row too long for the card is refused."""
        if self.plan is None:
            return ""
        card, before = self.plan.card, self.plan.before
        first = ("status", "subtasks", *_UPDATE_HINT_ORDER)
        last = ("title", "description")
        keys = [k for k in first if k in card]
        keys += [k for k in card if k not in first and k not in last]
        keys += [k for k in last if k in card]
        parts = []
        for key in keys:
            value = card[key]
            name = _UPDATE_HINT_LABEL.get(key, key)
            if key in before and before[key] != value:
                old = _hint_value(key, before[key])
                parts.append(f"{name}: {old} → {_hint_value(key, value)}")
            else:
                parts.append(f"{name} → {_hint_value(key, value)}")
        return _unfence(", ".join(parts))

    async def send(self) -> Any:
        assert self.plan is not None
        tid = uuid_of(self.task_id, "task_id")
        if self.version:
            # HRD-10b: the version of this row's own read. A change while the
            # card waited is a 412, and `_apply_batch` names the row.
            updated = await patch(
                f"/projects/tasks/{tid}", self.plan.payload, params=self.plan.params,
                headers={"If-Match": self.version},
            )
        else:
            # The flag is off: the request of before, byte for byte.
            updated = await patch(
                f"/projects/tasks/{tid}", self.plan.payload, params=self.plan.params
            )
        updated["assignees"] = self.task.get("assignees") or []
        return updated

    def changed_since(self, current: dict[str, Any]) -> list[str] | None:
        if not self.version or self.plan is None:
            return None
        body = _changed_body(self.task, self.plan.payload, current)
        return [
            f"{UPDATE_WORDS.undone}: row {self.index} {self.ref}: "
            "the task changed after the card.",
            *(f"  {line}" for line in body),
        ]

    def touched(self, result: Any) -> set[str]:
        """The subtasks that this row's own cascade closed: the ``task_id``
        of each ``subtask_changes`` entry of the PATCH reply
        (``routes/projects/tasks.py``, ``cascade.complete_subtree``)."""
        changes = result.get("subtask_changes") if isinstance(result, dict) else None
        ids: set[str] = set()
        for change in changes if isinstance(changes, list) else ():
            raw = change.get("task_id") if isinstance(change, dict) else None
            try:
                ids.add(uuid_of(raw, "subtask_changes.task_id"))
            except GatewayRefusal:
                continue
        return ids

    async def after_own_write(self, touched: set[str]) -> list[str] | None:
        """HRD-10b, F1. An earlier row of this card closed this task through
        its cascade, so the version of the card is stale by the member's own
        act. A 412 would then name a change that nobody else made.

        The row reads the task again (one GET) and sends THAT version. A
        third party that writes after this read still meets a 412. This is
        narrower than no ``If-Match``, which would let each later change in.
        Before the read, a third-party change of a field on the card is still
        named: the row compares those fields of the card's read and of the
        new read, and does not send when one differs. The status is left out
        of that compare, because the cascade itself wrote it. A change of a
        field off the card, or of the status, between the card and the
        cascade is not caught. If the read fails, the row sends no
        ``If-Match`` and the PATCH gives its own answer."""
        if not self.version or self.task_id not in touched or self.plan is None:
            return None
        try:
            now = (await _task(self.task_id))[1]
        except Exception:  # the read is best effort: no version, the PATCH decides
            self.version = ""
            return None
        payload = {k: v for k, v in self.plan.payload.items() if k != "status_id"}
        if _changed_rows(payload, self.task, now):
            return self.changed_since(now)
        self.version = str(now.get("updated_at") or "").strip()
        return None

    def done(self, result: Any) -> list[str]:
        assert self.plan is not None
        lane = self.plan.lane
        return [
            *_task_line(result, str(lane.get("name")) if lane else ""),
            *level_note(str(self.args.get("priority") or ""), result),
            *_subtask_receipt(result, "subtasks_completed", "complete"),
        ]


def _update_rows(changes: str) -> list[_UpdateRow] | str:
    """The rows of ``changes``, or the refusal that names the bad row."""
    parsed = _json_rows(changes, UPDATE_ROW_KEYS, UPDATE_FORMAT, "update_tasks")
    if isinstance(parsed, str):
        return parsed
    rows: list[_UpdateRow] = []
    seen: dict[str, int] = {}
    for i, item in enumerate(parsed, start=1):
        try:
            task_id = uuid_of(item.get("task_id"), f"Row {i}: task_id")
        except GatewayRefusal as exc:
            return f"{exc} Nothing was changed."
        if task_id in seen:
            return (
                f"Rows {seen[task_id]} and {i} name the same task. Put every change of one "
                "task in one row. Nothing was changed."
            )
        seen[task_id] = i
        args = {k: _update_arg(k, v) for k, v in item.items() if k != "task_id"}
        rows.append(_UpdateRow(i, task_id, args))
    return rows


async def _update_plan(row: _UpdateRow, on: bool | None = None) -> None:
    """Read the task and plan the row through `_plan_task_edit`. Reads only.
    *on* is the ONE flag read of `update_tasks` (HRD-10b)."""
    est = row.args.get("estimate_mins")
    # update_task's int argument refuses "1h" and 1.5. int() would drop the
    # first and round the second, so the row says so instead.
    bad_estimate = est not in (None, "", 0, "0") and (
        _int_or_none(est) is None or (isinstance(est, float) and not est.is_integer())
    )
    try:
        row.task = (await _task(row.task_id))[1]
        # HRD-10b: the version of the read that plans the row and that the
        # card shows. Taken BEFORE the card, as `update_task` takes it.
        row.version = _card_version(row.task, on)
        if bad_estimate:
            row.why = "the estimate must be a whole number of minutes"
            return
        planned = await _plan_task_edit(row.task, **row.args)
    except GatewayRefusal as exc:
        if not _named_refusal(exc):
            raise
        row.why = _refusal_words(exc)
        return
    if isinstance(planned, str):
        row.why = _row_reason(planned)
    elif planned.question:
        # No prompt in the middle of a batch: the row names its own answer.
        row.why = (
            "the task has open subtasks. Ask the member whether to finish them too, "
            "then change this task on its own"
        )
    else:
        from acb_skills.ask_tools import _ROW_HINT_MAX

        row.plan = planned
        if len(row.hint) > _ROW_HINT_MAX:
            row.plan = None
            row.why = (
                "the change is too long to show in full on one card row. "
                "Change this task on its own"
            )


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def update_tasks(changes: str) -> str:
    """Change many tasks with ONE approval, a different change for each task.
    Use it for 3 or more related changes. For 1 or 2 changes, call
    update_task once for each. For ONE value across many tasks, use
    bulk_update. changes is a JSON list with one object per task:
    {"task_id": "<full_id>", "due": "2026-03-01", "status": "Done"}. A row
    takes the same arguments as update_task: title, description, status, due,
    start, estimate_mins, tags, clear, priority, important, leveraged, type,
    fields and include_subtasks. To change owners, use assign. Rows apply in
    card order, so put a parent with include_subtasks before its child. The
    tool checks every row first. A row that
    update_task would refuse is named on the card and left out. A row that
    needs an include_subtasks answer is left out too, with no question. The
    member sees ONE card with a checkbox for each row, shown as before →
    after, unticks a wrong one, and approves once. The receipt names each
    task changed and each one that was not, with why. Never change a task
    again that the receipt lists."""
    rows = _update_rows(changes)
    if isinstance(rows, str):
        return rows
    # HRD-10b: ONE read of the flag for the whole call. The rows plan at the
    # same time, and a reload in the middle must not split them.
    on = _precondition_on()
    await _each_at_once(rows, functools.partial(_update_plan, on=on))
    ready = [r for r in rows if r.ready]
    stuck = [r for r in rows if not r.ready]
    if not ready:
        return "\n".join(
            ["No change of these can be made. Nothing was changed."]
            + [f"not changed: row {r.index} {r.ref}: {r.why}" for r in stuck]
        )
    body = {
        f"cannot change {k}": f"{r.ref}: {_row_reason(r.why)}" for k, r in enumerate(stuck, start=1)
    }
    # No count on the card: a count goes stale when the member unticks a row.
    more = " and the tasks below" if len(ready) > 1 else ""
    if any(r.version for r in ready):
        # HRD-10b: ONE fact for the versions of every row on the card. It is
        # defence in depth for a future grant of a card with rows. Today a
        # card with rows is never a PlainCard, so a late approve (HRD-22) or
        # a stored call (RESUME-2a) never applies here, and a replay always
        # shows a new card. That rule is the safety today. This tool binds
        # no other fact for this card. Flag off: no fact, the card of before.
        _bind_card_facts(
            task_versions=_versions_fact([(r.task_id, r.version) for r in ready])
        )
    asked = await _ask_batch(
        "Update these tasks?",
        f"{ready[0].ref}{more} · untick a task to leave it out",
        body,
        list(ready),
    )
    if isinstance(asked, str):
        return asked
    chosen, left = asked
    out = await _apply_batch(chosen)
    head = f"Changed {out.made} task{'s' if out.made != 1 else ''}:"
    return _batch_receipt(UPDATE_WORDS, head, out, chosen, left, list(stuck))


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def watch(target_id: str, kind: str = "task", stop: bool = False) -> str:
    """Watch a task or a project for the member, so its changes reach their
    notifications. kind is task or project. stop=true unwatches. Watching
    is the member's own subscription and touches nothing shared."""
    which = str(kind or "task").strip().lower()
    if which not in ("task", "project"):
        return "kind is task or project."
    if which == "task":
        rid, row = await _task(target_id)
        label = _ref(row)
        path = f"/projects/tasks/{rid}/watch"
    else:
        pid = uuid_of(target_id, "project_id")
        row = await get(f"/projects/nodes/{pid}")
        label = data(row.get("name"))
        path = f"/projects/nodes/{pid}/watch"
    verb = "Stop watching" if stop else "Watch"
    if not await _confirm(
        title=f"{verb} this {which}?", detail=label, context=_fields_block({which: label})
    ):
        return _not_confirmed()
    if stop:
        await delete(path)
        return f"You no longer watch {label}.\n  full_id: {row.get('id')}"
    await put(path)
    return f"You now watch {label}.\n  full_id: {row.get('id')}"


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def complete(task_id: str, include_subtasks: str = "") -> str:
    """Mark a task done. This moves the task's SHARED status to its
    project's done lane, for everyone. To reopen, set a status by name with
    update_task. include_subtasks (yes or no): yes completes the open
    subtasks too, each in its own Done lane. When the task has open subtasks
    and no answer is given, the tool asks first (D-PM-38)."""
    wanted = _subtasks_wanted(include_subtasks)
    tid, task = await _task(task_id)
    if task.get("completed_at"):
        return f"{_ref(task)} is already done."
    count = await _subtask_counts(tid)
    if wanted is None and count.open:
        return ask_about_subtasks(task, count.open, "complete", count.capped)
    card = {"task": _ref(task), "status": "the project's done lane"}
    card.update(_subtask_line("complete", bool(wanted), count.open, count.capped))
    if not await _confirm(
        title="Mark this task done?",
        detail=_ref(task),
        context=_fields_block(card),
    ):
        return _not_confirmed()
    params = {"include_subtasks": True} if wanted else None
    row = await post(f"/projects/tasks/{tid}/complete", params=params)
    merged = {**task, **(row if isinstance(row, dict) else {})}
    return "\n".join(
        [
            "Done:",
            *_task_line(merged, "done"),
            *_subtask_receipt(row, "subtasks_completed", "complete"),
        ]
    )


#: What a defer writes on the gateway (`personal.defer_task`).
_DEFER_DISPOSITION = "SOMEDAY"


def _defer_scope(task: dict[str, Any]) -> str:
    """The defer card's scope, chosen the way `_overlay_card` chooses its own.

    F2: the card says only what `personal.defer_task` does. It writes SOMEDAY
    and the date in the member's own overlay, so an open task shows in their
    Maybe later. A finished task reads as Done whatever the overlay says
    (`personal.effective_disposition`), and SOMEDAY does not reopen it (D77
    choice 3). Nothing moves the task on the date, so no text here promises a
    return. The reopen arm keeps the card honest if that rule ever changes.
    """
    if task.get("completed_at"):
        if _DEFER_DISPOSITION in _REOPENING:
            return "reopens the task on the board, and puts it in Maybe later in your own view"
        return "your own view only: the task stays Done, and the board does not change"
    return "your own view only: the task goes to Maybe later, and the board does not change"


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def defer(task_id: str, until: str) -> str:
    """Put a task in Maybe later in the member's own view, with a defer date
    (YYYY-MM-DD). Nothing moves the task on that date. The board and other
    people see no change, and a finished task stays Done."""
    when = str(until or "").strip()
    if len(when) != 10:
        return "until is a date, YYYY-MM-DD."
    tid, task = await _task(task_id)
    done = bool(task.get("completed_at")) and _DEFER_DISPOSITION not in _REOPENING
    if not await _confirm(
        title="Set a defer date on this task?" if done else "Move this task to Maybe later?",
        detail=_ref(task),
        context=_fields_block({
            "task": _ref(task), "defer date": when, "scope": _defer_scope(task),
        }),
    ):
        return _not_confirmed()
    await post(f"/projects/tasks/{tid}/defer", {"until": when})
    said = (f"Set the defer date of {_ref(task)} to {when}. The task stays Done." if done
            else f"Moved {_ref(task)} to Maybe later, with the defer date {when}.")
    return f"{said} This is in your own view only.\n  full_id: {tid}"


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def unarchive_task(task_id: str) -> str:
    """Bring an archived task back onto its board. This is the undo of
    archiving. list_tasks with include_archived=true finds archived tasks."""
    tid, task = await _task(task_id)
    if not task.get("archived_at"):
        return f"{_ref(task)} is not archived."
    if not await _confirm(
        title="Restore this task?",
        detail=_ref(task),
        context=_fields_block(
            {"task": _ref(task), "archived": (task.get("archived_at") or "")[:10]}
        ),
    ):
        return _not_confirmed()
    row = await post(f"/projects/tasks/{tid}/unarchive")
    merged = {**task, **(row if isinstance(row, dict) else {}), "archived_at": None}
    return "\n".join(["Restored:", *_task_line(merged)])


# ── Projects ─────────────────────────────────────────────────────────────────


async def _same_name_sibling(name: str, parent_id: Any) -> dict[str, Any] | None:
    """The live node under *parent_id* (None: a space) that has *name*, if any.

    Names compare without case and without outer spaces. An archived node
    does not count. A folder counts: a folder and a project of one name under
    one parent confuse the member just the same.

    Task 4096: under a parent, the member's own tree counts too (``personal``,
    which ``rows`` does not hold). At the top it does not, because a new node
    there is a team space, and a personal root is no sibling of it.
    """
    want = str(name or "").strip().casefold()
    payload = (await get("/projects/tree")) or {}
    found: list[dict[str, Any]] = []

    def walk(nodes: list[dict[str, Any]]) -> None:
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            # Task 3885. A node under a hidden parent has no parent id, and
            # it is no top-level sibling of anything: skip it.
            if (
                not node.get("archived_at")
                and node.get("parent_hidden") is not True
                and (node.get("parent_project_id") or None) == (parent_id or None)
                and str(node.get("name") or "").strip().casefold() == want
            ):
                found.append(node)
            walk(node.get("children") or [])

    walk(payload.get("rows") or [])
    if parent_id:
        walk(payload.get("personal") or [])
    return found[0] if found else None


#: Task 4096: one lock for each name under one parent, so two ``create_project``
#: calls of one process cannot both pass the second check before a POST. The
#: running loop is in the key, because an ``asyncio.Lock`` serves one loop. An
#: entry goes when no call holds its lock.
_CREATE_LOCKS: weakref.WeakValueDictionary[tuple[Any, ...], asyncio.Lock] = (
    weakref.WeakValueDictionary()
)


def _create_lock(name: str, parent_id: Any) -> asyncio.Lock:
    """The lock of one new node: its parent and its name, as the check reads them."""
    key = (asyncio.get_running_loop(), parent_id or None, name.strip().casefold())
    lock = _CREATE_LOCKS.get(key)
    if lock is None:
        lock = _CREATE_LOCKS[key] = asyncio.Lock()
    return lock


def _twin_answer(twin: dict[str, Any], parent_label: str) -> str:
    """The answer of ``create_project`` when the node is there already."""
    return (
        f"{data(twin.get('name'))} already exists under {parent_label}, so I made no "
        f"second one.\n  full_id: {twin.get('id')}\n"
        "Use it, or ask for a different name."
    )


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def create_project(
    name: str,
    parent_project_id: str = "",
    kind: str = "project",
    description: str = "",
    lead: str = "",
) -> str:
    """Create a space (no parent), a folder, a project or a subproject.
    parent_project_id is a `full_id` from projects_tree. kind is project
    or folder. lead is an email or a person's name. The card names the
    parent. Archive is the undo."""
    label = str(name or "").strip()
    if not label:
        return "A project needs a name."
    if lead.strip():
        refused = await _held_param_refusal("create_project", "lead")
        if refused:
            return refused
    which = str(kind or "project").strip().lower()
    if which not in ("project", "folder"):
        return "kind is project or folder."
    payload: dict[str, Any] = {"name": label, "kind": which}
    parent_label = "the top level (a new space)"
    if parent_project_id.strip():
        pid = uuid_of(parent_project_id, "parent_project_id")
        parent = await get(f"/projects/nodes/{pid}")
        payload["parent_project_id"] = pid
        parent_label = data(parent.get("name"))
        # Task 3596, the production case (session a8296fc6): the helper made
        # a project, then made a second one of the SAME name under the first.
        # A node never takes the name of its own parent: point to the parent.
        if str(parent.get("name") or "").strip().casefold() == label.casefold():
            return (
                f"{parent_label} already exists, and a {which} cannot sit under a parent of "
                f"the same name, so I made no second one.\n  full_id: {pid}\n"
                "Use it, or ask for a different name."
            )
    if description.strip():
        payload["description"] = description.strip()
    if lead.strip():
        payload["lead"] = await _resolve_assignee(lead, dispatch=False)
    # HRD-16 / task 3596: one turn never makes two nodes of one name under
    # one parent. The first create is already in the tree, so a repeat finds
    # it and points to it, before any card.
    parent_id = payload.get("parent_project_id")
    twin = await _same_name_sibling(label, parent_id)
    if twin:
        return _twin_answer(twin, parent_label)
    if not await _confirm(
        title=f"Create this {which}?",
        detail=f"{data(label)} under {parent_label}",
        context=_fields_block({**payload, "under": parent_label}),
    ):
        return _not_confirmed()
    # Task 4096: two calls of one response both pass the check above before
    # either card. So check again after the approval, and hold the lock of
    # this name until the POST answers.
    async with _create_lock(label, parent_id):
        twin = await _same_name_sibling(label, parent_id)
        if twin:
            return _twin_answer(twin, parent_label)
        row = await post("/projects/nodes", payload)
    _act_ran(when=bool(row.get("id")))  # Task 3595: the node exists, with its id.
    return (
        f"Created {which} {data(row.get('name'))} under {parent_label}.\n  full_id: {row.get('id')}"
    )


#: The icons Space Settings offers (``lib/tree.ts`` ``SPACE_ICON_CHOICES``).
#: ``tests/unit/test_projects_project_fields.py`` holds the two lists equal,
#: so the chat never stores an icon the picker cannot draw.
SPACE_ICONS = (
    "Boxes", "Layers", "LayoutGrid", "Package",
    "Rocket", "Target", "Flag", "Star",
    "Building2", "Briefcase", "Users", "Globe",
    "Cpu", "Code", "Wrench", "Zap",
    "Palette", "Camera", "Megaphone", "ShoppingCart",
    "BookOpen", "Lightbulb", "Shield", "Truck",
    "Headphones", "Coffee", "Gem", "Puzzle",
    "Factory", "FlaskConical", "Printer", "Hammer",
    "Cog", "Database", "Server", "Cloud",
    "Home", "Landmark", "Mountain", "Waves",
    "Wallet", "CreditCard", "TrendingUp", "Activity",
    "Mail", "Phone", "MessageSquare", "Video",
    "Radio", "Mic", "PenTool", "Newspaper",
    "Calendar", "Clock", "Timer", "Sun",
    "Moon", "Flame", "Car", "Stethoscope",
    "Bot", "Brain", "Sparkles", "Monitor",
)
#: The colour slots of the categorical ramp, 1-based on the wire
#: (``core.ICON_SLOT_RANGE``, held equal by the same test).
ICON_SLOT_RANGE = (1, 12)
#: The settings a space keeps for its whole subtree (``core.LIFECYCLE_FIELDS``).
_ROOT_ONLY = ("archive_after_months", "close_after_months", "timezone")
#: ``update_project``'s clear words: each empties one setting.
_PROJECT_CLEAR = {
    "icon": ("icon",),
    "icon_slot": ("icon_slot",),
    "archive_after_months": ("archive_after_months",),
    "close_after_months": ("close_after_months",),
}


def _zone_refusal(name: str) -> str:
    """``""`` for an IANA zone, else the refusal (the route's own check,
    ``core.validate_lifecycle_settings``, said before the card)."""
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        # OSError: "America" is a directory of the zone database, not a zone.
        return f"timezone is an IANA name such as Asia/Kolkata, not {data(name)}."
    return ""


def _project_settings(
    node: dict[str, Any],
    icon: str,
    icon_slot: int,
    archive_after_months: int,
    close_after_months: int,
    timezone: str,
    clear: str,
) -> tuple[dict[str, Any], dict[str, Any]] | str:
    """The settings half of ``update_project``: ``(payload, before)``, or the
    refusal. Each check is the route's, said before the card."""
    payload: dict[str, Any] = {}
    if icon.strip():
        found = [i for i in SPACE_ICONS if i.lower() == icon.strip().lower()]
        if not found:
            return f"icon is one of the Space Settings icons: {', '.join(SPACE_ICONS)}."
        payload["icon"] = found[0]
    if _int_or_none(icon_slot) is not None:
        low, high = ICON_SLOT_RANGE
        if not low <= int(icon_slot) <= high:
            return f"icon_slot is a colour slot from {low} to {high}, not {icon_slot}."
        payload["icon_slot"] = int(icon_slot)
    for key, months in (
        ("archive_after_months", archive_after_months),
        ("close_after_months", close_after_months),
    ):
        if _int_or_none(months) is not None:
            if int(months) < 1:
                return f"{key} is a whole number of months, 1 or more. clear switches it off."
            payload[key] = int(months)
    if timezone.strip():
        refusal = _zone_refusal(timezone.strip())
        if refusal:
            return refusal
        payload["timezone"] = timezone.strip()
    refusal = _clear_into(
        payload, clear, _PROJECT_CLEAR,
        {"timezone": "A timezone cannot be cleared. Set timezone=UTC instead."},
    ) or _level_refusal(node, payload)
    return refusal or (payload, {k: node.get(k) for k in payload})


def _clear_into(
    payload: dict[str, Any],
    clear: str,
    words: dict[str, tuple[str, ...]],
    refused: dict[str, str] | None = None,
) -> str:
    """Put a ``None`` in *payload* for each field a ``clear`` word empties,
    and ``""``, or the refusal. A word that is also set is refused, never
    guessed. *refused* answers a word that may not be cleared."""
    for word in _split(clear):
        key = word.lower()
        if refused and key in refused:
            return refused[key]
        fields = words.get(key)
        if fields is None:
            return f"clear takes {', '.join(words)}, not {data(word)}."
        for field in fields:
            if field in payload:
                return f"{word} is both set and cleared. Pass one of the two."
            payload[field] = None
    return ""


def _level_refusal(node: dict[str, Any], payload: dict[str, Any]) -> str:
    """The two level rules of the node routes, before the card: an icon
    belongs to a space, and the lifecycle policy to a root (``tree.py``
    ``_refuse_identity_off_a_space`` and ``_refuse_lifecycle_on_child``)."""
    if is_root(node):
        return ""
    if {"icon", "icon_slot"} & set(payload):
        return (
            f"The icon and its colour belong to a space. {data(node.get('name'))} is not a "
            "space, so its marker is its run state or a folder."
        )
    if set(_ROOT_ONLY) & set(payload):
        return (
            "The lifecycle months and the timezone are settings of the space, and its "
            f"whole subtree takes them. {data(node.get('name'))} is not a space. Set them "
            "on its space."
        )
    return ""


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def update_project(
    project_id: str,
    name: str = "",
    description: str = "",
    status: str = "",
    lead: str = "",
    icon: str = "",
    icon_slot: int = 0,
    archive_after_months: int = 0,
    close_after_months: int = 0,
    timezone: str = "",
    clear: str = "",
) -> str:
    """Rename a node, change its description, its run state (active,
    paused, stopped) or its lead. Only the arguments you pass change. The
    card shows before → after. Re-parenting is a move (S3), and archiving
    is its own act.
    The settings of a SPACE (a node with no parent), as Space Settings and
    the Lifecycle panel set them: icon is a Space Settings icon name, such
    as Rocket. icon_slot is its colour, 1 to 12. archive_after_months
    archives done and cancelled work untouched for that many months.
    close_after_months closes open work untouched for that many months.
    timezone is an IANA name, such as Asia/Kolkata, for the midnight those
    months are measured from. clear switches settings off: icon, icon_slot,
    archive_after_months, close_after_months (comma-separated)."""
    pid = uuid_of(project_id, "project_id")
    if lead.strip():
        refused = await _held_param_refusal("update_project", "lead")
        if refused:
            return refused
    node = await get(f"/projects/nodes/{pid}")
    settings = _project_settings(
        node, icon, icon_slot, archive_after_months, close_after_months, timezone, clear
    )
    if isinstance(settings, str):
        return settings
    payload: dict[str, Any] = dict(settings[0])
    before: dict[str, Any] = dict(settings[1])
    if name.strip():
        payload["name"] = name.strip()
        before["name"] = node.get("name")
    if description.strip():
        payload["description"] = description.strip()
        before["description"] = (node.get("description") or "")[:200]
    if status.strip():
        state = status.strip().lower()
        if state not in ("active", "paused", "stopped"):
            return "status is active, paused or stopped. Archiving is a separate act."
        payload["status"] = state
        before["status"] = node.get("status")
    if lead.strip():
        payload["lead"] = await _resolve_assignee(lead, dispatch=False)
        before["lead"] = node.get("lead")
    if not payload:
        return "Nothing to change. Pass at least one field."
    if not await _confirm(
        title="Update this project?",
        detail=data(node.get("name")),
        context=_fields_block(payload, before=before),
    ):
        return _not_confirmed()
    row = await patch(f"/projects/nodes/{pid}", payload)
    shown = [
        f"{key} {'off' if row.get(key) is None else data(row.get(key))}"
        for key in settings[0]
    ]
    tail = f" Settings: {' · '.join(shown)}." if shown else ""
    return f"Updated {data(row.get('name'))}.{tail}\n  full_id: {pid}"


# ── Reports ──────────────────────────────────────────────────────────────────

#: The route's `reports.SECTIONS`, held equal by
#: `tests/unit/test_projects_report_sections_lockstep.py`. `outlook`,
#: `capacity`, `pulse`, `waiting`, `agent_runs`, `quality`, `hygiene`,
#: `conflicts` and `rebalance` are opt-in: a report carries one only when the
#: member asks. EM-13: `milestones`, `all_projects`, `date_moves` and
#: `client_update` are opt-in
#: too, and :func:`report_sections` holds them back while the plan view is off.
REPORT_SECTIONS = (
    "all_projects", "milestones", "date_moves", "finished", "throughput", "outlook",
    "load", "capacity", "pulse", "stuck", "waiting", "agent_runs", "quality",
    "hygiene", "conflicts", "rebalance", "client_update",
)


def report_sections() -> tuple[str, ...]:
    """The sections that the org of this run may ask for. The route refuses
    the ones of the plan while ``PROJECTS_PLAN_VIEW_ORGS`` does not hold the org."""
    if plan_view_on():
        return REPORT_SECTIONS
    return tuple(s for s in REPORT_SECTIONS if s not in PLAN_SECTIONS)


#: WS-27bn R5d (§9 Q13). The words of the server's 403, in
#: ``reports.CHANGE_REFUSED``. A test pins the two as one sentence.
REPORT_CHANGE_REFUSED = "Only the author of this report or an admin may change it."


async def _report_change(
    report_id: str, project_id: str, payload: dict[str, Any], config: dict[str, Any],
) -> str:
    """The UPDATE path of ``report_save``.

    The route changes `name` and `config` only, and it REPLACES `config`
    (reports.py `update_report`), so the tool merges the member's change into
    the saved config first and never sends a scope: a report's scope cannot
    change, and the card must not say it can. Save a new report for another
    scope.
    """
    rid = uuid_of(report_id, "report_id")
    if project_id.strip():
        return (
            "A saved report keeps its scope. Save a new report for another "
            "project, or leave project_id empty to change this one."
        )
    existing = await get(f"/projects/reports/{rid}") or {}
    if existing.get("can_edit") is False:
        # WS-27bn R5d (§9 Q13). The server computed the rule. Say it, and
        # show no card that the PATCH would refuse.
        return f"{REPORT_CHANGE_REFUSED}\n  report_id: {rid}"
    if config:
        merged = dict(existing.get("config") or {})
        merged.update(config)
        payload["config"] = merged
    if not payload:
        return "Nothing to change."
    card = dict(payload)
    if "config" in card:
        card["config"] = ", ".join(f"{k} {v}" for k, v in payload["config"].items())
    if not await _confirm(
        title="Change this report?",
        detail=data(existing.get("name")),
        context=_fields_block(card),
    ):
        return _not_confirmed()
    row = await patch(f"/projects/reports/{rid}", payload)
    return f"Updated report {data(row.get('name'))}.\n  full_id: {rid}"


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def report_save(
    name: str, project_id: str = "", sections: str = "", weeks: int = 0, report_id: str = ""
) -> str:
    """Save a report definition, or change one (pass report_id). A report
    stores the question: scope (project_id, or empty for the portfolio),
    sections (comma-separated from finished, throughput, outlook, load,
    capacity, pulse, stuck, waiting, agent_runs, quality, hygiene,
    conflicts, rebalance; outlook, capacity, pulse, waiting, agent_runs,
    quality, hygiene, conflicts and rebalance are never there unless asked
    for) and
    weeks. Where the org plans with milestones, "milestones" is a section of
    one project: the answer, the plan and what holds it up. "all_projects" is each
    project on one date picture, the worst first. "date_moves" is how the milestone dates of one project
    moved. "client_update" is what a client may read of one project. It stands
    alone, and the member writes its note in the Reports app. Render it
    with report_render. Delivery and schedules stay in the Reports app."""
    label = str(name or "").strip()
    asked = [s.strip().lower() for s in _split(sections)]
    known = report_sections()
    bad = [s for s in asked if s not in known]
    if bad:
        return f"sections are from {', '.join(known)}, not {', '.join(bad)}."
    config: dict[str, Any] = {}
    if asked:
        config["sections"] = asked
    wk = _int_or_none(weeks)
    if wk is not None:
        config["weeks"] = wk
    payload: dict[str, Any] = {}
    if label:
        payload["name"] = label
    scope = "the portfolio"
    if report_id.strip():
        return await _report_change(report_id, project_id, payload, config)
    if "client_update" in asked:
        # EM-13e. What was done this week is news for the client, so the period
        # ends today, as in the ready report.
        if not project_id.strip():
            return "A client update is for one project. Pass project_id."
        config = {"weeks": 2, **config, "skip_current_week": False}
    if config:
        payload["config"] = config
    if project_id.strip():
        pid = uuid_of(project_id, "project_id")
        node = await get(f"/projects/nodes/{pid}")
        payload["project_id"] = pid
        scope = data(node.get("name"))
    if not label:
        return "A report needs a name."
    if not await _confirm(
        title="Save this report?",
        detail=f"{data(label)} · {scope}",
        context=_fields_block({**payload, "scope": scope}),
    ):
        return _not_confirmed()
    row = await post("/projects/reports", payload)
    return f"Saved report {data(row.get('name'))} for {scope}.\n  full_id: {row.get('id')}"


# ── Vocabulary — statuses, types, fields, tags (S2b) ─────────────────────────
#
# A vocabulary write lands on the tree's ROOT (types, fields, tags) or on the
# nearest node that owns a status set. The card names that node, because
# "add a type to Website" reaches every project in Website's tree, and "add a
# status" to a subproject that inherits its lanes changes every sibling's
# board. Authority is the route's: a status write needs the settings
# permission (`admin.assert_can_manage_settings`); a type, field or tag write
# needs only visibility today (board H-4 records the gap). The card is
# consent, never authority. An org-wide row (WS-27bj) is minted only when the
# member says `org_wide=true`, and the route refuses it without the
# organization settings permission.
#
# Owner directive 2026-10-07 (`projects_agent_parity.md` §16): the tool never
# decides a permission. It calls the write, and the server allows or refuses
# it. The ONE check before a card is :func:`status_edit_refusal`, and it reads
# the server's own answer (`may_edit` and `edit_refusal` on the status-set
# read, from `core.can_manage_settings`, the write's predicate). Nothing here
# infers a permission from a role, an owner node or where a row lives.

STATUS_CATEGORIES = ("backlog", "todo", "in_progress", "done", "cancelled", "triage")
FIELD_TYPES = ("text", "number", "date", "select", "multi_select", "boolean", "url")
FREQS = ("daily", "weekly", "monthly", "yearly")
ANCHORS = ("due", "completed")
DISPOSITIONS = ("INBOX", "NEXT", "WAITING", "SOMEDAY", "PROJECT", "REFERENCE", "DONE", "TRASH")
ENERGIES = ("low", "medium", "high")


def status_guard_on(status_set: dict[str, Any]) -> bool:
    """True when the status-set read says ``guard_on`` (PST-4).

    The tool never reads the setting. The route is the ONE reader of
    ``STATUS_SET_GUARD_ORGS`` and returns the answer. Only an explicit
    ``True`` counts, so an older gateway means "off".
    """
    return status_set.get("guard_on") is True


def _n_projects(n: int) -> str:
    return f"{n} project{'' if n == 1 else 's'}"


def shared_reach(status_set: dict[str, Any]) -> int:
    """N of "changes the statuses of {owner} for {N} projects" (§9.4 ``reach``).

    The read counts each board that an edit changes. An older read has
    ``used_by`` only. A project that uses a set is always one of them.
    """
    n = int(status_set.get("reach") or status_set.get("used_by") or 0)
    return max(n, 1) if status_set.get("owns") is False else n


def shared_set_line(status_set: dict[str, Any]) -> str:
    """The card words when an edit reaches other projects, or ``""``.

    ``""`` with the flag off, so the card is as before this slice.
    """
    if not status_guard_on(status_set):
        return ""
    n = shared_reach(status_set)
    if n < 2 and status_set.get("owns") is not False:
        return ""
    return (
        f"Changes the statuses of {data(status_set.get('owner_name'))} "
        f"for {_n_projects(n)}"
    )


def shared_set_refusal(status_set: dict[str, Any], node_name: Any) -> str:
    """The refusal when a project that does not own its set asks for a change.

    Said BEFORE any card (PST-4, task 1790). On 2026-11-05 the chat added and
    renamed lanes of a set that 28 projects share, because the id it passed
    was a subproject that used the space's set. The words name the owner and
    N, and offer ``set_status_set`` mode=own first.
    """
    owner = data(status_set.get("owner_name"))
    kind = "space" if status_set.get("owner_kind") == "space" else "project"
    n = shared_reach(status_set)
    return "\n".join([
        f"{REFUSED} {data(node_name)} uses the statuses of the {kind} {owner}. "
        f"{_n_projects(n)} {'shares' if n == 1 else 'share'} that set, so a change here "
        f"changes {'it' if n == 1 else f'all {n}'}. "
        "Nothing was done.",
        "Next: To change the statuses of this project only, call set_status_set "
        "with mode=own first. That gives the project a copy, and then you change "
        "the copy. To change the shared set on purpose, ask the member. Then call "
        "this tool again with change_whole_set=true.",
    ])


def status_edit_refusal(
    status_set: dict[str, Any],
    node_name: Any,
    *,
    guard_shared: bool = False,
    change_shared: bool = False,
    switch: bool = False,
) -> str:
    """The server's "no" before a status card, or ``""`` to go on.

    PST-4: with ``guard_shared`` and the read's ``guard_on``, a project that
    does not own its set is also refused (:func:`shared_set_refusal`), unless
    the member asked for the shared change (``change_shared``). The flag is
    the route's (``guard_on``). With it off, nothing here changes.

    *status_set* is ``GET /projects/nodes/{id}/status-set``. Its ``may_edit``
    is ``core.can_manage_settings``, the predicate the status write checks,
    and its ``edit_refusal`` is the write's own 403 words. So a member is not
    shown a card that the write will refuse, and the words are the server's.

    WS-64 PJM-2: ``switch`` asks about the switch of this project's own set.
    ``may_switch`` answers it, because a member of a sub-project may take a
    set of its own while the lanes above belong to a space. A read with no
    ``may_switch`` answers with ``may_edit``, as before.

    ⚠️ Only an explicit ``False`` stops the tool. A read that does not carry
    the flag (an older gateway) lets the tool go on to the card, and the
    write then decides. Fence: ``tests/unit/test_projects_agent_grants.py``.
    """
    may = status_set.get("may_edit")
    if switch:
        may = status_set.get("may_switch", may)
    if may is not False:
        if (
            guard_shared
            and not change_shared
            and status_guard_on(status_set)
            and status_set.get("owns") is False
        ):
            return shared_set_refusal(status_set, node_name)
        return ""
    said = str(status_set.get("edit_refusal") or "").strip()
    lines = [
        f"{REFUSED} The server says that this member may not edit the statuses "
        f"of {data(node_name)}. Nothing was done."
    ]
    if said:
        lines.append(f"Gateway said: {data(said)}")
    lines.append(
        "Next: Tell the member what the gateway said. Do not try again, and do "
        "not try another tool for the same act."
    )
    return "\n".join(lines)


async def _node(project_id: str) -> tuple[str, dict[str, Any]]:
    pid = uuid_of(project_id, "project_id")
    return pid, await get(f"/projects/nodes/{pid}")


def is_team_space(node: dict[str, Any]) -> bool:
    """True for a team SPACE: a root of kind project that is not personal.

    The gateway's rule (``core.is_team_space``). A space holds projects, not
    tasks. The member's own root (``personal`` true) holds the Inbox, so it
    is not a space here.
    """
    # The gateway's node read always carries the key. A read without it is
    # not judged here, and the gateway still refuses the write.
    if "parent_project_id" not in node or not is_root(node):
        return False
    if node.get("personal"):
        return False
    return str(node.get("kind") or "project") == "project"


async def _projects_inside(space_id: str) -> list[dict[str, Any]]:
    """The live projects and subprojects inside one space, in tree order."""
    try:
        roots = ((await get("/projects/tree")) or {}).get("rows") or []
    except GatewayRefusal:
        return []
    space = next((r for r in roots if str(r.get("id")) == space_id), None)
    if space is None:
        return []
    out: list[dict[str, Any]] = []

    def walk(nodes: list[dict[str, Any]], path: str) -> None:
        for node in nodes or []:
            if not isinstance(node, dict) or node.get("archived_at"):
                continue
            name = str(node.get("name") or "")
            if str(node.get("kind") or "project") != "folder":
                out.append({**node, "_path": f"{path}{name}"})
            walk(node.get("children") or [], f"{path}{name} / ")

    walk(space.get("children") or [], "")
    return out


async def space_refusal(pid: str, node: dict[str, Any], *, act: str = "created") -> str:
    """``""`` when ``node`` may hold tasks. Else the text the model reads.

    Said BEFORE any card (2026-10-26). The chat once filed six tasks on a
    space because the page named the space, and the member found none of
    them. The text lists the projects inside, so the model can pick one the
    member named, or ask which one. The gateway refuses the same write.
    """
    if not is_team_space(node):
        return ""
    name = data(node.get("name"))
    inside = await _projects_inside(pid)
    lines = [
        f"{name} is a space. A space holds projects, not tasks, so nothing was {act}.",
    ]
    if inside:
        lines.append(f"The projects inside {name}:")
        # Every project, with no cap: the model must not pick from a part.
        for row in inside:
            lines.append(f"- {data(row['_path'])} · full_id: {row.get('id')}")
        lines.append(
            "Next: use one of these only when the member's words name it. "
            "Otherwise ask the member which project, and list these names. "
            "Do not pick one yourself."
        )
    else:
        lines.append(
            "Next: the space has no project yet. Ask the member which project to use, "
            "or whether to create one with create_project."
        )
    return "\n".join(lines)


async def _vocab(project_id: str, kind: str) -> list[dict[str, Any]]:
    """One of the four vocabulary lists."""
    pid = uuid_of(project_id, "project_id")
    paths = {
        "statuses": f"/projects/nodes/{pid}/statuses",
        "types": f"/projects/nodes/{pid}/types",
        "fields": f"/projects/nodes/{pid}/fields",
        "tags": f"/projects/nodes/{pid}/tags",
    }
    return ((await get(paths[kind])) or {}).get("rows") or []


async def _root_of(pid: str, node: dict[str, Any]) -> dict[str, Any]:
    """The tree's root, walked up through ``parent_project_id``.

    Types, fields and tags are root-scoped, so the card names the root and
    not the node the member pointed at (S2b review). Capped, because a cycle
    is a database fault and not a reason to loop.
    """
    current = node
    for _ in range(8):
        # Task 3852. A hidden parent ends the walk with no root, also when the
        # gateway sends no id for it (slice 2). The caller names no space.
        if current.get("parent_hidden") is True:
            raise LookupError("the parent is hidden")
        parent = current.get("parent_project_id")
        if not parent:
            return current
        parent_id = uuid_of(str(parent), "parent_project_id")
        current = await get(f"/projects/nodes/{parent_id}")
    return current


#: The space on a card when the member cannot see the root of the tree
#: (``chat_failure_modes.md`` §8, Q5). The card names no hidden space.
HIDDEN_SPACE = "the space above it"

#: The words of each vocabulary kind on the reach line (HRD-9a).
REACH_WORDS = {"tags": "tags", "fields": "custom fields", "types": "task types"}


class _Space:
    """The root of a tree, which owns a root-local tag, field or type (HRD-9a).

    ``name`` is ``None`` when the member cannot see the root, so the card says
    :data:`HIDDEN_SPACE`. ``projects`` is N, the projects of the tree that
    hold tasks, or ``None`` when the read failed. ``hidden`` is true only when
    the gateway said that the member cannot see the root. A read that failed
    also gives no name, and it is not that.
    """

    def __init__(self, root_id: str | None, name: Any, projects: int | None,
                 *, hidden: bool = False) -> None:
        self.id = root_id
        self.name = name
        self.projects = projects
        self.hidden = hidden

    @property
    def words(self) -> str:
        """The space on a card: its fenced name, or :data:`HIDDEN_SPACE`."""
        return data(self.name) if self.name is not None else HIDDEN_SPACE


def _reach_count(body: Any) -> int | None:
    """N from the reach read, or ``None`` for an answer of another shape.

    Task 6484: a hidden root has ``root_id`` null and ``root_hidden`` true, and
    N still counts. A null id with no true flag is another shape.
    """
    if not isinstance(body, dict):
        return None
    if not body.get("root_id") and body.get("root_hidden") is not True:
        return None
    n = body.get("projects")
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        return None
    return n


async def _space_of(pid: str, node: dict[str, Any]) -> _Space:
    """The space of ``node``, and N (HRD-9a, ``chat_failure_modes.md`` §6).

    ``GET /projects/nodes/{id}/vocabulary/reach`` gives both, and
    ``core.vocabulary_reach`` counts. A read that fails gives the space from
    the walk of :func:`_root_of`, and no N. A walk that fails too gives
    :data:`HIDDEN_SPACE`. So no read here stops the write: the card always
    shows, and the route decides the write.
    """
    try:
        node_id = uuid_of(pid, "project_id")
        body = await get(f"/projects/nodes/{node_id}/vocabulary/reach")
    except Exception:  # a card detail, never a write
        body = None
    n = _reach_count(body)
    if n is not None:
        root = body.get("root_id")
        return _Space(str(root) if root else None, body.get("root_name"), n,
                      hidden=body.get("root_hidden") is True)
    try:
        root = await _root_of(pid, node)
    except LookupError:  # a hidden parent ends the walk: the card names no space
        return _Space(None, None, None, hidden=True)
    except Exception:
        return _Space(None, None, None)
    root_id = root.get("id")
    return _Space(str(root_id) if root_id else None, root.get("name"), None)


def shared_vocab_line(kind: str, space: _Space) -> str:
    """The card words when a root-local row reaches 2 or more projects, or ``""``.

    HRD-9a: "Changes the task types of «Space» for 5 projects". With N of 1,
    or with no N, the card has no line (§8, Q3), as PST-4 has none.
    """
    if space.projects is None or space.projects < 2:
        return ""
    return f"Changes the {REACH_WORDS[kind]} of {space.words} for {_n_projects(space.projects)}"


def _with_line(detail: str, line: str) -> str:
    """``detail``, and the reach line after it when there is one (as PST-4)."""
    return f"{detail}. {line}" if line else detail


def _card_place(space: _Space | None, node: dict[str, Any]) -> str:
    """The ``project`` row of an edit card: the space of a root-local row.

    An org-wide row has no space (``space`` is ``None``), and its card keeps
    the node, as before HRD-9a.
    """
    return data(node.get("name")) if space is None else space.words


def _tree_scope(space: _Space, node: dict[str, Any]) -> str:
    """``«Root» and every project in its tree`` for the card."""
    if space.id is not None and space.id == str(node.get("id")):
        return f"{space.words} and every project under it"
    if space.name is None:
        return f"the space above {data(node.get('name'))}, and its whole tree"
    return f"{space.words}, the root of {data(node.get('name'))}, and its whole tree"


def _local(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Root-local rows only. A root-local row may SHADOW an org-wide one of
    the same name (D-PM-16), so a duplicate check compares these alone. A row
    of a hidden root is root-local too."""
    return [r for r in rows if not _org_wide(r)]


def _org_wide(row: dict[str, Any]) -> bool:
    """True for a row that every project shares.

    Task 6484: a row of a root that the member cannot see has no ``project_id``
    either, and ``owner_hidden`` is true. It is not organization-wide.
    """
    return row.get("project_id") is None and not _owner_hidden(row)


def _owner_hidden(row: dict[str, Any]) -> bool:
    """True for a type, tag or field of a root that the member cannot see."""
    return row.get("owner_hidden") is True


def owner_refusal(row: dict[str, Any]) -> str:
    """``""``, or the text for a row of a root that the member cannot see.

    Task 6484 (``project_management_app.md`` §14.9, acceptance A7). The gateway
    answers 404 to a change of such a row. So the tool says it before the card,
    and it names no space (§14.9 rule 4).
    """
    if not _owner_hidden(row):
        return ""
    return (
        f"{data(row.get('name'))} belongs to a space or project that is not visible to you. "
        "The server refuses the change. Nothing was done. A task can still use it. "
        "Ask a person who can open that space or project to change it."
    )


def _yes_no(value: str, what: str) -> bool | None:
    """``yes``/``no`` → bool, empty → None (leave it), anything else refuses."""
    v = str(value or "").strip().lower()
    if not v:
        return None
    if v in ("yes", "true", "y", "1"):
        return True
    if v in ("no", "false", "n", "0"):
        return False
    raise GatewayRefusal(f"{what} is yes or no.")


def _category_words(category: Any) -> str:
    """A category key in words, for text the model reads: in_progress → in progress."""
    return str(category or "").replace("_", " ")


def _next_position(rows: list[dict[str, Any]]) -> int:
    taken = [int(r.get("position") or 0) for r in rows]
    return (max(taken) + 10) if taken else 10


def _place_args(slot: int, after: str) -> tuple[int, str]:
    """``slot`` (1-based, 0 = not given) and ``after`` (a lane name, empty = not given)."""
    return max(int(slot or 0), 0), str(after or "").strip()


def _place_refusal(
    rows: list[dict[str, Any]], cat: str, self_id: str, slot: int, after: str,
) -> str:
    """The refusal BEFORE the card when the place cannot be: a slot past the
    stage, or an ``after`` that is not a lane of the stage. ``""`` to go on.

    The route refuses the same places with a 422. Saying it first means the
    member never approves a card that cannot succeed (PST-4 review).
    """
    others = [r for r in rows if r.get("category") == cat and str(r.get("id")) != self_id]
    size = len(others) + 1
    stage = _category_words(cat)
    names = ", ".join(data(r.get("name")) for r in others)
    if after:
        if any(str(r.get("name") or "").strip().lower() == after.lower() for r in others):
            return ""
        return (
            f"{REFUSED} No lane named {data(after)} is in the {stage} stage"
            + (f". Its other lanes, in order: {names}." if names else ", and it has no other lane.")
            + " Nothing was done.\nNext: Name a lane of this stage in after, or pass slot."
        )
    if slot > size:
        return (
            f"{REFUSED} Slot {slot} is outside the {stage} stage. The stage has {size} "
            f"place{'' if size == 1 else 's'} for this lane, so the slot is 1 to {size}. "
            "Nothing was done.\nNext: Pass a slot in that range, or name a lane of this "
            "stage in after."
        )
    return ""


def _place_words(rows: list[dict[str, Any]], cat: str, self_id: str, slot: int, after: str) -> str:
    """A place for the card: ``3 of 4 in its stage`` or ``after «Review»``."""
    if after:
        return f"after {data(after)}"
    size = len([r for r in rows if r.get("category") == cat and str(r.get("id")) != self_id]) + 1
    return f"{slot} of {size} in its stage"


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def create_status(
    project_id: str,
    name: str,
    category: str = "todo",
    color: str = "",
    slot: int = 0,
    after: str = "",
    change_whole_set: bool = False,
) -> str:
    """Add a status lane. category is backlog, todo, in_progress, done,
    cancelled or triage. color is one of six hues: gray, red, amber, green,
    blue or violet. Another colour maps to the nearest hue. The lane lands
    LAST in its stage in the set the project uses. slot (1-based, inside the
    stage) or after (a lane name of the same stage) places it elsewhere. The
    card names the project that owns that set, because a subproject may
    inherit its lanes from a parent. Pass change_whole_set=true only when the
    member asks to change a set that other projects share. Deleting a lane is
    a guarded act."""
    pid, node = await _node(project_id)
    label = str(name or "").strip()
    if not label:
        return "A status needs a name."
    cat = str(category or "todo").strip().lower()
    if cat not in STATUS_CATEGORIES:
        return f"category is one of {', '.join(STATUS_CATEGORIES)}."
    owner = (await get(f"/projects/nodes/{pid}/status-set")) or {}
    refused = status_edit_refusal(
        owner, node.get("name"), guard_shared=True, change_shared=change_whole_set,
    )
    if refused:
        return refused
    guard = status_guard_on(owner)
    place, behind = _place_args(slot, after)
    rows = await _vocab(pid, "statuses")
    if _matches_by_name(rows, label):
        return f"{data(label)} already exists here. The statuses are: {_names(rows)}."
    bad_place = _place_refusal(rows, cat, "", place, behind) if (place or behind) else ""
    if bad_place:
        return bad_place
    payload: dict[str, Any] = {"name": label, "category": cat}
    shown: dict[str, Any] = {}
    # slot and after are open in every org (a tool schema cannot be dark). The
    # flag only decides what happens with NO place: last in the stage by slot
    # (on), or the old raw position (off).
    if behind:
        payload["after"] = behind
    elif place or guard:
        payload["slot"] = place or len([r for r in rows if r.get("category") == cat]) + 1
    else:
        payload["position"] = _next_position(rows)
    if "slot" in payload or "after" in payload:
        shown["position"] = _place_words(rows, cat, "", payload.get("slot", 0), behind)
    if color.strip():
        payload["color"] = hue_of(color)
    set_of = "this project" if owner.get("owns") else data(owner.get("owner_name"))
    shared = shared_set_line(owner)
    wire = {k: v for k, v in payload.items() if k not in ("slot", "after")}
    if not await _confirm(
        title="Add this status?",
        detail=(
            f"{data(label)} in {data(node.get('name'))}"
            + (f". {shared}" if shared else "")
        ),
        context=_fields_block(
            {**wire, **shown, "project": data(node.get("name")), "status set": set_of}
        ),
    ):
        return _not_confirmed()
    row = await post(f"/projects/nodes/{pid}/statuses", payload)
    where = (
        f"to the statuses of {data(owner.get('owner_name'))}, used by {data(node.get('name'))}"
        if guard and owner.get("owns") is False
        else f"to {data(node.get('name'))}"
    )
    return (
        f"Added status {data(row.get('name') or label)} "
        f"(category: {_category_words(row.get('category') or cat)}) "
        f"{where}.\n  status_id: {row.get('id')}"
    )


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def update_status(
    project_id: str,
    status: str,
    name: str = "",
    category: str = "",
    color: str = "",
    position: int = -1,
    slot: int = 0,
    after: str = "",
    change_whole_set: bool = False,
) -> str:
    """Rename, recategorise, recolour or reorder one lane, found by NAME in
    the project's set. Only the arguments you pass change. A rename changes
    what every task in the lane reads. color is one of gray, red, amber,
    green, blue or violet. To reorder, pass slot (1-based, inside the stage of
    the lane) or after (a lane name of the same stage). A lane never leaves
    its stage by a reorder. position is a raw sort key, so do not guess it.
    Pass change_whole_set=true only when the member asks to change a set that
    other projects share. The card shows before → after."""
    pid, node = await _node(project_id)
    owner = (await get(f"/projects/nodes/{pid}/status-set")) or {}
    refused = status_edit_refusal(
        owner, node.get("name"), guard_shared=True, change_shared=change_whole_set,
    )
    if refused:
        return refused
    guard = status_guard_on(owner)
    place, behind = _place_args(slot, after)
    if guard and position >= 0:
        return (
            "position is a raw sort key, and the tool does not send it. Pass slot "
            "(1-based, inside the stage of the lane) or after (a lane name of the "
            "same stage). Nothing was done."
        )
    row = await _resolve_status(pid, status)
    sid = uuid_of(str(row.get("id")), "status_id")
    payload: dict[str, Any] = {}
    before: dict[str, Any] = {}
    if name.strip():
        payload["name"] = name.strip()
        before["name"] = row.get("name")
    if category.strip():
        cat = category.strip().lower()
        if cat not in STATUS_CATEGORIES:
            return f"category is one of {', '.join(STATUS_CATEGORIES)}."
        payload["category"] = cat
        before["category"] = row.get("category")
    if color.strip():
        payload["color"] = hue_of(color)
        before["color"] = row.get("color")
    if position >= 0:
        payload["position"] = int(position)
        before["position"] = row.get("position")
    send = dict(payload)
    if place or behind:
        if place and behind:
            return "Pass slot or after, not both."
        rows = await _vocab(pid, "statuses")
        cat = str(payload.get("category") or row.get("category"))
        bad_place = _place_refusal(rows, cat, str(row.get("id")), place, behind)
        if bad_place:
            return bad_place
        here = [r for r in rows if r.get("category") == row.get("category")]
        send["after" if behind else "slot"] = behind or place
        payload["position"] = _place_words(rows, cat, str(row.get("id")), place, behind)
        if row.get("category") == cat:
            at = next((i for i, r in enumerate(here) if r.get("id") == row.get("id")), 0)
            before["position"] = f"{at + 1} of {len(here)} in its stage"
    if not payload:
        return "Nothing to change. Pass at least one field."
    shared = shared_set_line(owner)
    if not await _confirm(
        title="Change this status?",
        detail=(
            f"{data(row.get('name'))} in {data(node.get('name'))}"
            + (f". {shared}" if shared else "")
        ),
        context=_fields_block({**payload, "project": data(node.get("name"))}, before=before),
    ):
        return _not_confirmed()
    updated = await patch(f"/projects/statuses/{sid}", send)
    return (
        f"Updated status {data(updated.get('name') or row.get('name'))} "
        f"(category: {_category_words(updated.get('category') or row.get('category'))}).\n"
        f"  status_id: {sid}"
    )


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def create_type(
    project_id: str,
    name: str,
    icon: str = "",
    color: str = "",
    is_default: bool = False,
    is_epic: bool = False,
    org_wide: bool = False,
) -> str:
    """Add a task type to the project's root. is_default makes new tasks
    start as it. is_epic makes it a top level in the hierarchy rule.
    org_wide=true mints it for every project, and the server decides
    whether the member may. An org-wide type cannot be the default.
    color is one of gray, red, amber, green, blue or violet.
    Deleting a type is a guarded act; tasks keep existing, untyped."""
    if org_wide:
        refused = await _held_param_refusal("create_type", "org_wide")
        if refused:
            return refused
    pid, node = await _node(project_id)
    label = str(name or "").strip()
    if not label:
        return "A task type needs a name."
    rows = await _vocab(pid, "types")
    if _matches_by_name(_local(rows), label):
        return f"{data(label)} already exists here. The types are: {_names(rows)}."
    # An org-wide row keeps its card of today, so it reads no space (HRD-9a).
    space = None if org_wide else await _space_of(pid, node)
    payload: dict[str, Any] = {"name": label}
    if icon.strip():
        payload["icon"] = icon.strip()
    if color.strip():
        payload["color"] = hue_of(color)
    if is_default and org_wide:
        # The route's rule (admin.create_type): the default is each project's
        # own choice. Refused here, so the card is not shown for a 422.
        return "An organization-wide type cannot be the default. Set one per project."
    if is_default:
        payload["is_default"] = True
    if is_epic:
        payload["is_epic"] = True
    if org_wide:
        payload["scope"] = "org"
    where = "every project (organization-wide)" if space is None else _tree_scope(space, node)
    reach = "" if space is None else shared_vocab_line("types", space)
    if not await _confirm(
        title="Add this task type?",
        detail=_with_line(f"{data(label)} in {where}", reach),
        context=_fields_block({**payload, "project": data(node.get("name")), "scope": where}),
    ):
        return _not_confirmed()
    row = await post(f"/projects/nodes/{pid}/types", payload)
    return f"Added type {data(row.get('name') or label)} to {where}.\n  type_id: {row.get('id')}"


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def update_type(
    project_id: str,
    type_name: str,
    name: str = "",
    icon: str = "",
    color: str = "",
    make_default: bool = False,
    epic: str = "",
) -> str:
    """Rename, re-icon, recolour a task type found by NAME, make it the
    project's default (make_default=true), or set epic to yes or no. Only
    the arguments you pass change. The Epic system type cannot be renamed
    or un-flagged; the route says so. color is one of gray, red, amber,
    green, blue or violet."""
    pid, node = await _node(project_id)
    rows = await _vocab(pid, "types")
    row = _one_named(rows, type_name, "type")
    refused = owner_refusal(row)
    if refused:
        return refused
    tid = uuid_of(str(row.get("id")), "type_id")
    payload: dict[str, Any] = {}
    before: dict[str, Any] = {}
    if name.strip():
        payload["name"] = name.strip()
        before["name"] = row.get("name")
    if icon.strip():
        payload["icon"] = icon.strip()
        before["icon"] = row.get("icon")
    if color.strip():
        payload["color"] = hue_of(color)
        before["color"] = row.get("color")
    demoted = ""
    if make_default:
        payload["is_default"] = True
        before["is_default"] = row.get("is_default")
        # `admin._clear_other_defaults` un-defaults the rest. The card names
        # the one that loses, because that is the other half of the act.
        current = [t for t in rows if t.get("is_default") and t.get("id") != row.get("id")]
        demoted = ", ".join(data(type_word(t)) for t in current)
    flag = _yes_no(epic, "epic")
    if flag is not None:
        payload["is_epic"] = flag
        before["is_epic"] = row.get("is_epic")
    if not payload:
        return "Nothing to change. Pass at least one field."
    if _org_wide(row) and set(payload) - {"name"}:
        # `refuse_org_wide_rescope` allows a rename only on an org-wide type.
        # Said here, before the card, not as a 422 after it.
        return (
            f"{data(type_word(row))} is organization-wide. Only its name can change "
            "from here. Set an icon, colour or default on a project's own type."
        )
    # HRD-9a: a root-local type is the space's, so the card names the space
    # and N. An org-wide type keeps its card of today.
    space = None if _org_wide(row) else await _space_of(pid, node)
    scope = "organization-wide" if space is None else space.words
    reach = "" if space is None else shared_vocab_line("types", space)
    card: dict[str, Any] = dict(payload)
    if demoted:
        card["no longer the default"] = demoted
    if _org_wide(row):
        card["scope"] = "organization-wide — every project"
    if not await _confirm(
        title="Change this task type?",
        detail=_with_line(f"{data(type_word(row))} in {scope}", reach),
        context=_fields_block({**card, "project": _card_place(space, node)}, before=before),
    ):
        return _not_confirmed()
    updated = await patch(f"/projects/types/{tid}", payload)
    return f"Updated type {data(type_word(updated) or type_word(row))}.\n  type_id: {tid}"


def _field_of(rows: list[dict[str, Any]], wanted: str) -> dict[str, Any]:
    """A field by its name OR its key. Every match, never the first."""
    target = str(wanted or "").strip().lower()
    found = [
        r
        for r in rows
        if target
        and (
            str(r.get("name") or "").strip().lower() == target
            or str(r.get("field_key") or "").strip().lower() == target
        )
    ]
    if len(found) == 1:
        return found[0]
    if not found:
        keys = ", ".join(
            f"{data(r.get('name'))} ({data(r.get('field_key'))})"
            for r in rows
            if r.get("field_key")
        )
        raise GatewayRefusal(
            f"No custom field is called {data(wanted)} here. The fields are: {keys or '(none)'}."
        )
    raise GatewayRefusal(f"{data(wanted)} matches more than one field. Pass its key.")


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def create_field(
    project_id: str,
    name: str,
    field_type: str = "text",
    options: str = "",
    description: str = "",
    required: bool = False,
    org_wide: bool = False,
) -> str:
    """Add a custom field to the project's root. field_type is text, number,
    date, select, multi_select, boolean or url. options is comma-separated,
    for select and multi_select. required=true means a task cannot MOVE
    into this project without a value. org_wide=true mints it for every
    project. The key is derived from the name and never changes."""
    if org_wide:
        refused = await _held_param_refusal("create_field", "org_wide")
        if refused:
            return refused
    pid, node = await _node(project_id)
    label = str(name or "").strip()
    if not label:
        return "A custom field needs a name."
    kind = str(field_type or "text").strip().lower()
    if kind not in FIELD_TYPES:
        return f"field_type is one of {', '.join(FIELD_TYPES)}."
    choices = _split(options)
    if kind in ("select", "multi_select") and not choices:
        return f"A {kind} field needs options."
    if choices and kind not in ("select", "multi_select"):
        # `clean_options` drops them silently for any other type, and the
        # card would have listed them. Refused instead.
        return f"Options belong to a select or multi_select field, not {kind}."
    rows = await _vocab(pid, "fields")
    if _matches_by_name(_local(rows), label):
        return f"A field called {data(label)} already exists here."
    # An org-wide row keeps its card of today, so it reads no space (HRD-9a).
    space = None if org_wide else await _space_of(pid, node)
    if required and space is not None and space.hidden:
        # Task 6656. The create works, and the PATCH that sets `required` is
        # 404 for a root that the member cannot see. So one approved card
        # would end half done. Refused before the card.
        return (
            f"{data(label)} cannot be a required field here. It belongs to the space "
            f"above {data(node.get('name'))}, and that space is not visible to you. "
            "Nothing was done. Add the field without required, or ask a person who can "
            "open that space to add it."
        )
    payload: dict[str, Any] = {"name": label, "field_type": kind}
    if choices:
        payload["options"] = choices
    if description.strip():
        payload["description"] = description.strip()
    if org_wide:
        payload["scope"] = "org"
    where = "every project (organization-wide)" if space is None else _tree_scope(space, node)
    reach = "" if space is None else shared_vocab_line("fields", space)
    card: dict[str, Any] = {**payload, "project": data(node.get("name")), "scope": where}
    if required:
        # The create route's INSERT carries no `required` column
        # (custom_fields.py `create_field`); only the PATCH sets it. The
        # card shows the flag, and the tool sets it right after the create,
        # under the one card, through `update_field`'s route (COMPOSITE).
        card["required"] = "a task cannot move into this project without a value"
    if not await _confirm(
        title="Add this custom field?",
        detail=_with_line(
            f"{data(label)} ({kind}) in {where}" + (" · required" if required else ""), reach,
        ),
        context=_fields_block(card),
    ):
        return _not_confirmed()
    row = await post(f"/projects/nodes/{pid}/fields", payload)
    fid = uuid_of(str(row.get("id")), "field_id")
    if required:
        await patch(f"/projects/fields/{fid}", {"required": True})
    return (
        f"Added field {data(row.get('name') or label)} (key {data(row.get('field_key'))}, {kind}"
        f"{', required' if required else ''}) to {where}.\n  field_id: {fid}"
    )


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def update_field(
    project_id: str,
    field: str,
    name: str = "",
    description: str = "",
    options: str = "",
    required: str = "",
    field_type: str = "",
) -> str:
    """Change a custom field found by NAME or KEY: its label, description,
    options (comma-separated, REPLACES the list; an option still in use
    cannot be dropped), required (yes or no) or type (only while no task
    holds a value). The key never changes. The card shows before → after."""
    pid, node = await _node(project_id)
    row = _field_of(await _vocab(pid, "fields"), field)
    refused = owner_refusal(row)
    if refused:
        return refused
    fid = uuid_of(str(row.get("id")), "field_id")
    payload: dict[str, Any] = {}
    before: dict[str, Any] = {}
    if name.strip():
        payload["name"] = name.strip()
        before["name"] = row.get("name")
    if description.strip():
        payload["description"] = description.strip()
        before["description"] = row.get("description")
    if options.strip():
        payload["options"] = _split(options)
        before["options"] = row.get("options")
    flag = _yes_no(required, "required")
    if flag is not None:
        payload["required"] = flag
        before["required"] = row.get("required")
    if field_type.strip():
        kind = field_type.strip().lower()
        if kind not in FIELD_TYPES:
            return f"field_type is one of {', '.join(FIELD_TYPES)}."
        payload["field_type"] = kind
        before["field_type"] = row.get("field_type")
    if not payload:
        return "Nothing to change. Pass at least one field."
    # HRD-9a: a root-local field is the space's, so the card names the space
    # and N. An org-wide field keeps its card of today.
    space = None if _org_wide(row) else await _space_of(pid, node)
    scope = "organization-wide" if space is None else space.words
    reach = "" if space is None else shared_vocab_line("fields", space)
    card: dict[str, Any] = dict(payload)
    if _org_wide(row):
        card["scope"] = "organization-wide — every project"
    if not await _confirm(
        title="Change this custom field?",
        detail=_with_line(
            f"{data(row.get('name'))} (key {data(row.get('field_key'))}) in {scope}", reach,
        ),
        context=_fields_block({**card, "project": _card_place(space, node)}, before=before),
    ):
        return _not_confirmed()
    updated = await patch(f"/projects/fields/{fid}", payload)
    return (
        f"Updated field {data(updated.get('name') or row.get('name'))} "
        f"(key {row.get('field_key')}).\n  field_id: {fid}"
    )


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def create_tag(
    project_id: str, name: str, color: str = "", description: str = "", org_wide: bool = False
) -> str:
    """Register a tag on the project's root, with a colour and a
    description. A tag typed onto a task registers itself; this is for
    naming one before it is used, or giving it a colour (gray, red, amber,
    green, blue or violet). org_wide=true
    mints it for every project. Deleting a tag is a guarded act."""
    if org_wide:
        refused = await _held_param_refusal("create_tag", "org_wide")
        if refused:
            return refused
    pid, node = await _node(project_id)
    label = str(name or "").strip()
    if not label:
        return "A tag needs a name."
    rows = await _vocab(pid, "tags")
    if _matches_by_name(_local(rows), label):
        return f"{data(label)} already exists here. The tags are: {_names(rows)}."
    # An org-wide row keeps its card of today, so it reads no space (HRD-9a).
    space = None if org_wide else await _space_of(pid, node)
    payload: dict[str, Any] = {"name": label}
    if color.strip():
        payload["color"] = hue_of(color)
    if description.strip():
        payload["description"] = description.strip()
    if org_wide:
        payload["scope"] = "org"
    where = "every project (organization-wide)" if space is None else _tree_scope(space, node)
    reach = "" if space is None else shared_vocab_line("tags", space)
    if not await _confirm(
        title="Add this tag?",
        detail=_with_line(f"{data(label)} in {where}", reach),
        context=_fields_block({**payload, "project": data(node.get("name")), "scope": where}),
    ):
        return _not_confirmed()
    row = await post(f"/projects/nodes/{pid}/tags", payload)
    return f"Added tag {data(row.get('name') or label)} to {where}.\n  tag_id: {row.get('id')}"


async def _rename_count(gid: str, row: dict[str, Any]) -> int:
    """How many tasks a rename of a root-local tag rewrites (HRD-9a).

    ``tags._rewrite`` changes each task of the tree that wears the tag, an
    archived task too. The list's ``task_count`` counts open tasks only, so
    it is short. ``GET /tags/{id}/impact`` counts with the scope of the
    rewrite, as ``merge_tags`` reads it. A failed read gives the list's
    count, so the card always shows.
    """
    try:
        tag_id = uuid_of(gid, "tag_id")
        hit = await get(f"/projects/tags/{tag_id}/impact")
    except Exception:  # a card detail, never a write
        hit = None
    tasks = hit.get("tasks") if isinstance(hit, dict) else None
    if isinstance(tasks, int) and not isinstance(tasks, bool):
        return tasks
    return int(row.get("task_count") or 0)


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def update_tag(
    project_id: str, tag: str, name: str = "", color: str = "", description: str = ""
) -> str:
    """Rename, recolour or describe a tag found by NAME. A rename rewrites
    every task that wears the tag, and the card says how many. Renaming
    onto an existing tag is refused by the route. color is one of gray, red,
    amber, green, blue or violet. Merging is a guarded act."""
    pid, node = await _node(project_id)
    row = _one_named(await _vocab(pid, "tags"), tag, "tag")
    refused = owner_refusal(row)
    if refused:
        return refused
    gid = uuid_of(str(row.get("id")), "tag_id")
    payload: dict[str, Any] = {}
    before: dict[str, Any] = {}
    if name.strip():
        payload["name"] = name.strip()
        before["name"] = row.get("name")
    if color.strip():
        payload["color"] = hue_of(color)
        before["color"] = row.get("color")
    if description.strip():
        payload["description"] = description.strip()
        before["description"] = row.get("description")
    if not payload:
        return "Nothing to change. Pass at least one field."
    card: dict[str, Any] = dict(payload)
    size = ""
    # HRD-9a: a root-local tag is the space's, so the card names the space
    # and N. An org-wide tag keeps its card of today.
    space = None if _org_wide(row) else await _space_of(pid, node)
    if "name" in payload and _org_wide(row):
        # An org-wide rename rewrites the tasks of each space that keeps no
        # tag of its own with that name (`core.governed_tasks_scope`). The
        # chat can read that count: `GET /tags/{id}/impact`, a read of
        # delete_tag in the manifest (PS-3b). HRD-9b puts it on this card.
        # Until then the card says the scope and no count, as before.
        card = {"scope": "organization-wide — every project's tasks that wear it", **payload}
        size = " · organization-wide"
    elif "name" in payload:
        # The count FIRST on a rename: it is the size of the act. The route
        # rewrites every task that wears the tag (tags.py `_rewrite`).
        worn = await _rename_count(gid, row)
        card = {"tasks renamed": worn, **payload}
        size = f" · renames {worn} task{'s' if worn != 1 else ''}"
    elif _org_wide(row):
        card["scope"] = "organization-wide — every project"
    scope = "organization-wide" if space is None else space.words
    reach = "" if space is None else shared_vocab_line("tags", space)
    if not await _confirm(
        title="Change this tag?",
        detail=_with_line(f"{data(row.get('name'))} in {scope}{size}", reach),
        context=_fields_block({**card, "project": _card_place(space, node)}, before=before),
    ):
        return _not_confirmed()
    updated = await patch(f"/projects/tags/{gid}", payload)
    retagged = updated.get("retagged")
    tail = f" on {retagged} task{'s' if retagged != 1 else ''}" if "name" in payload else ""
    return f"Updated tag {data(updated.get('name') or row.get('name'))}{tail}.\n  tag_id: {gid}"


# ── A comment of the member's own ────────────────────────────────────────────


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def edit_comment(task_id: str, comment_id: str, body: str) -> str:
    """Reword a comment the member wrote. comment_id comes from task_detail's
    timeline or from comment's receipt. Only the author can edit, and the
    tool checks that before the card. The card shows the old text and the
    new. Newly @mentioned people are notified; the rest are not re-pinged."""
    text_body = str(body or "").strip()
    if not text_body:
        return "A comment needs a body."
    tid, task = await _task(task_id)
    aid = uuid_of(comment_id, "comment_id")
    timeline = await get(
        f"/projects/tasks/{tid}/timeline", {"kind": "comments", "page": 1, "page_size": 50}
    )
    rows = (timeline or {}).get("rows") or []
    old = next((r for r in rows if str(r.get("id")) == aid and r.get("type") == "comment"), None)
    if old is None:
        return (
            f"No comment with id {aid} is in the latest 50 timeline rows of {_ref(task)}. "
            "task_detail lists them."
        )
    from skill_projects.client import current_user_email

    author = str(old.get("created_by") or "").lower()
    if author != current_user_email().lower():
        return f"Only the author can edit a comment. This one is by {data(author)}."
    if not await _confirm(
        title="Edit your comment?",
        detail=f"on {_ref(task)}",
        context=_fields_block(
            {"body": text_body, **_told(text_body, old=old.get("body") or "")},
            before={"body": old.get("body")},
        ),
    ):
        return _not_confirmed()
    await patch(f"/projects/comments/{aid}", {"body": text_body})
    return f"Edited your comment on {_ref(task)} (comment id {aid}).\n  full_id: {tid}"


# ── The repeat rule ──────────────────────────────────────────────────────────


def _build_rule(
    freq: str,
    interval: int,
    weekdays: str,
    day_of_month: int,
    month_of_year: int,
    anchor: str,
    until: str,
    max_occurrences: int,
    default_weekday: int = 0,
    today: date | None = None,
) -> dict[str, Any] | str:
    """The rule as the route takes it (``RecurrenceIn``), or the refusal.

    The same checks ``recurrence.validate_rule`` makes, made here so the
    member reads the reason before a card, not a 422 after one.
    ``default_weekday`` is the day a weekly rule with no weekdays takes
    (Q1, :func:`_default_weekday`). Zero keeps the refusal. ``today`` is the
    member's date (:func:`_member_clock`), which an end date may not be
    before. ``None`` is the UTC date.
    """
    kind = str(freq or "").strip().lower()
    if kind not in FREQS:
        return f"freq is one of {', '.join(FREQS)}."
    try:
        # Absent is every 1. An explicit 0 is a mistake, never "every 1"
        # (the gateway's `validate_rule` says the same).
        every = 1 if interval in (None, "") else int(interval)
        numbers = [int(day_of_month or 0), int(month_of_year or 0), int(max_occurrences or 0)]
    except (TypeError, ValueError):
        return "interval, day_of_month, month_of_year and max_occurrences take whole numbers."
    day_of_month, month_of_year, max_occurrences = numbers
    out_of_range = _range_refusal(
        every, day_of_month, month_of_year, max_occurrences, until, today or _today()
    )
    if out_of_range:
        return out_of_range
    how = str(anchor or "due").strip().lower()
    if how not in ANCHORS:
        return f"anchor is {' or '.join(ANCHORS)}."
    rule: dict[str, Any] = {"freq": kind, "interval": every, "anchor": how}
    parts = _split(weekdays)
    if not all(p.isdigit() for p in parts):
        return "weekdays takes numbers, 1 (Monday) to 7 (Sunday)."
    days = [int(p) for p in parts]
    if any(d < 1 or d > 7 for d in days):
        return "weekdays takes 1 (Monday) to 7 (Sunday)."
    if kind == "weekly" and not days and 1 <= default_weekday <= 7:
        days = [default_weekday]
    if kind == "weekly" and not days:
        return "A weekly rule needs weekdays, 1 (Monday) to 7 (Sunday)."
    if kind in ("monthly", "yearly") and not day_of_month:
        return f"A {kind} rule needs day_of_month."
    if days:
        rule["weekdays"] = days
    if day_of_month:
        rule["day_of_month"] = day_of_month
    if month_of_year:
        rule["month_of_year"] = month_of_year
    if str(until or "").strip():
        rule["until_at"] = str(until).strip()
    if max_occurrences:
        rule["max_occurrences"] = max_occurrences
    return rule


def _range_refusal(
    every: int,
    day_of_month: int,
    month_of_year: int,
    max_occurrences: int,
    until: str,
    today: date,
) -> str:
    """The refusal for a number or a date out of range, else ``""``.

    Checked before the card (WS-46 P1 review), so a member never approves a
    rule the route then refuses, and ``_first_due`` never meets a bad month.
    Zero in the three optional numbers means "not given".
    """
    if not 1 <= every <= 365:
        return f"interval is 1 to 365, not {every}."
    if day_of_month and not 1 <= day_of_month <= 31:
        return f"day_of_month is 1 to 31, not {day_of_month}."
    if month_of_year and not 1 <= month_of_year <= 12:
        return f"month_of_year is 1 to 12, not {month_of_year}."
    if max_occurrences < 0:
        return f"max_occurrences is 1 or more, not {max_occurrences}."
    end_text = str(until or "").strip()
    if not end_text:
        return ""
    end = _date_of(end_text) if len(end_text) == 10 else None
    if end is None:
        return f"until is a date, YYYY-MM-DD, not {data(end_text)}."
    if end < today:
        return f"until is {end_text}, which is in the past. Give today or a later date."
    return ""


def _today() -> date:
    """The UTC date: what :func:`_member_clock` falls back to, and the date
    every read's legend states to the model."""
    return datetime.now(UTC).date()


async def _member_clock() -> tuple[date, str, str]:
    """``(today, zone, label)`` in the member's own zone (WS-46 P7, §8.1 item 4).

    From ``GET /projects/my/today``, which reads ``user_settings.timezone``,
    the zone the Tasks and the Calendar clients save. P1 took the UTC date,
    which is the wrong day for five and a half hours every evening in India.
    A gateway that does not serve the read yet (R6, during a deploy) answers
    UTC here, and a member with no saved zone gets UTC from the route. Either
    way the card names the zone, so the member sees the guess. Read only when
    a tool needs a day, so a call that guesses nothing costs no extra read.
    """
    try:
        day, zone, label = clock_of(await get("/projects/my/today"))
    except GatewayRefusal:
        return _today(), "UTC", "UTC"
    return (day, zone, label) if day is not None else (_today(), "UTC", "UTC")


def _date_of(value: Any) -> date | None:
    """``2026-10-09`` or ``2026-10-09T00:00:00+00:00`` → a date. Else ``None``."""
    raw = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


def _default_weekday(due: date | None, today: date, zone: str = "UTC") -> tuple[int, str]:
    """The day a weekly rule with no weekdays takes, and the card's reason.

    Q1, the owner, 2026-10-06: the due date's weekday, else today's. Today
    is the member's date in *zone* (WS-46 P7). The card names the day and
    the zone, so the member sees the guess and can decline.
    """
    if due is not None:
        return due.isoweekday(), f"{WEEKDAYS[due.isoweekday() - 1]}, the due date's weekday"
    day = today.isoweekday()
    return day, f"{WEEKDAYS[day - 1]}, today's weekday ({zone}), because no due date was given"


def _first_due(rule: dict[str, Any], today: date) -> date:
    """The first day on or after *today* that *rule* lands on (§8.1 item 5)."""
    freq = rule["freq"]
    if freq == "weekly":
        days = set(rule.get("weekdays") or [])
        ahead = (today + timedelta(days=n) for n in range(7))
        return next(d for d in ahead if d.isoweekday() in days)
    if freq == "daily":
        return today
    wanted = int(rule["day_of_month"])
    month = rule.get("month_of_year")
    if freq == "yearly" and month:
        for year in (today.year, today.year + 1):
            day = min(wanted, calendar.monthrange(year, int(month))[1])
            if date(year, int(month), day) >= today:
                return date(year, int(month), day)
    # Monthly, or yearly with no month: this month's day, else next month's.
    year, mon = today.year, today.month
    for _ in range(2):
        day = min(wanted, calendar.monthrange(year, mon)[1])
        if date(year, mon, day) >= today:
            return date(year, mon, day)
        year, mon = (year + 1, 1) if mon == 12 else (year, mon + 1)
    return today  # unreachable: next month's day is always ahead


#: `create_task`'s argument → the `set_recurrence` word `_build_rule` names.
_REPEAT_WORDS = {
    "freq": "repeat",
    "interval": "repeat_every",
    "weekdays": "repeat_on",
    "day_of_month": "repeat_day",
    "month_of_year": "repeat_month",
    "max_occurrences": "repeat_times",
    "anchor": "repeat_from",
    "until": "repeat_until",
}
_REPEAT_WORD = re.compile(r"\b(" + "|".join(_REPEAT_WORDS) + r")\b")


def _weekday_numbers(spoken: str) -> str:
    """``fri, 1`` → ``5,1``. A day name is accepted as well as its number."""
    out: list[str] = []
    for part in _split(spoken):
        word = part.lower()
        named = [
            i + 1 for i, d in enumerate(WEEKDAYS) if len(word) >= 3 and d.lower().startswith(word)
        ]
        out.append(str(named[0]) if len(named) == 1 else part)
    return ",".join(out)


class _Repeat:
    """The rule ``create_task`` sets after the create, under the same card.

    ``rule=None`` is a task that does not repeat. It adds nothing to the
    card and sends exactly what ``create_task`` sent before P1 (§8.2 item 5).
    """

    def __init__(
        self, rule: dict[str, Any] | None = None, first_due: str = "", day_note: str = ""
    ) -> None:
        self.rule = rule
        self.first_due = first_due
        self.day_note = day_note

    def due_at(self, due: str) -> str:
        """The member's due date, else the rule's first day (§8.1 item 5).
        "Every Friday" expects a Friday on the task."""
        return str(due or "").strip() or self.first_due

    @property
    def card_title(self) -> str:
        return "Create this repeating task?" if self.rule else "Create this task?"

    def detail(self) -> str:
        return f" · repeats {_rule_text(self.rule)}" if self.rule else ""

    def card_lines(self) -> dict[str, Any]:
        if not self.rule:
            return {}
        lines: dict[str, Any] = {"repeats": _rule_text(self.rule)}
        if self.day_note:
            lines["repeat day"] = f"{self.day_note}. Decline if you meant another day."
        if self.first_due:
            lines["first due"] = f"{self.first_due}, the first day the rule lands on"
        lines["next copy"] = NEXT_COPY
        return lines

    async def save(self, task_id: str) -> tuple[dict[str, Any], tuple[str, Exception] | None]:
        """The second write of the one approval (§8.1 item 3): the route's
        answer, or the failure that stops the receipt. Never a raise."""
        if not self.rule:
            return {}, None
        tid = uuid_of(task_id, "task_id")  # the writes fence: a canonical id
        try:
            return (await put(f"/projects/tasks/{tid}/recurrence", self.rule)) or {}, None
        except _WRITE_FAILED as exc:
            return {}, ("rule", exc)

    def receipt(
        self,
        task: dict[str, Any],
        lines: list[str],
        saved: dict[str, Any],
        failed: tuple[str, Exception] | None,
        extra: _NewFields | None = None,
    ) -> str:
        """What the member reads. A failed write is named, the task stays
        (item 6), and each write it did not try is listed."""
        if extra is not None and extra.values:
            # Saved by the create itself, so they hold even if a later write fails.
            lines = [*lines, "Fields set:", *extra.receipt_lines()]
        if failed is not None:
            left = (
                "the repeat rule. Use set_recurrence on this task to add it."
                if self.rule and failed[0] != "rule"
                else ""
            )
            return _create_stopped(task, lines, failed[0], failed[1], left)
        if not self.rule:
            return "\n".join(["Created:", *lines])
        rule = saved.get("rule") or self.rule
        return "\n".join(["Created:", *lines, f"It repeats {_rule_text(rule)}.", NEXT_COPY])


NO_REPEAT = _Repeat()


async def _repeat_for_create(
    *,
    repeat: str,
    every: int,
    on: str,
    day: int,
    month: int,
    anchor: str,
    until: str,
    times: int,
    due: str,
) -> _Repeat | str:
    """The rule ``create_task`` sets, :data:`NO_REPEAT`, or the refusal.

    A repeat argument with no ``repeat`` is refused, never dropped: the
    member asked for a rule, and a task with none is the failure P1 fixes.
    """
    if not str(repeat or "").strip():
        stray = [
            name
            for name, value in (
                ("repeat_on", on),
                ("repeat_day", day),
                ("repeat_month", month),
                ("repeat_from", anchor),
                ("repeat_until", until),
                ("repeat_times", times),
            )
            if str(value or "").strip() not in ("", "0")
        ]
        if every not in (None, "", 0, 1) or stray:
            names = ", ".join(stray or ["repeat_every"])
            return f"{names} needs repeat (one of {', '.join(FREQS)}). Nothing was created."
        return NO_REPEAT
    due_day = _date_of(due) if str(due or "").strip() else None
    if str(due or "").strip() and due_day is None:
        return "due is a date, YYYY-MM-DD."
    today, _zone, label = await _member_clock()
    weekday, note = _default_weekday(due_day, today, label)
    built = _build_rule(
        repeat, every, _weekday_numbers(on), day, month, anchor or "due", until, times,
        default_weekday=weekday, today=today,
    )
    if isinstance(built, str):
        # `_build_rule` speaks `set_recurrence`'s words. Name this tool's.
        return _REPEAT_WORD.sub(lambda m: _REPEAT_WORDS[m.group(1)], built)
    guessed = built["freq"] == "weekly" and not _split(on)
    first = ""
    if due_day is None and built["anchor"] == "due":
        try:
            first = _first_due(built, today).isoformat()
        except (ValueError, StopIteration):  # IllegalMonthError is a ValueError
            return "The rule gives no first date. Pass due as YYYY-MM-DD."
    return _Repeat(built, first, note if guessed else "")


def _weekly_days(
    freq: str,
    weekdays: str,
    current: dict[str, Any] | None,
    due_at: Any,
    clock: tuple[date, str, str],
) -> tuple[str, str]:
    """The weekdays ``set_recurrence`` sends, and the card's note for a guess.

    Days the member named win. A weekly rule that exists keeps its days, so
    "make it every 2 weeks" does not move the day (WS-46 P1 review). Only a
    task with no weekly rule takes the Q1 default (§8.1 item 8), the same
    default ``create_task`` takes.
    """
    given = _weekday_numbers(weekdays)
    if given or str(freq or "").strip().lower() != "weekly":
        return given, ""
    if current and current.get("freq") == "weekly" and current.get("weekdays"):
        return ",".join(str(d) for d in current["weekdays"]), ""
    day, note = _default_weekday(_date_of(due_at), clock[0], clock[2])
    return str(day), note


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def set_recurrence(
    task_id: str,
    freq: str = "",
    interval: int = 1,
    weekdays: str = "",
    day_of_month: int = 0,
    month_of_year: int = 0,
    anchor: str = "due",
    until: str = "",
    max_occurrences: int = 0,
    stop: bool = False,
) -> str:
    """Make a task repeat, change its cadence, or stop it (stop=true). freq
    is daily, weekly, monthly or yearly. interval is every N. weekdays is
    comma-separated 1 (Monday) to 7. A weekly rule with no weekdays takes
    the task's due weekday, else today's, and the card names the day.
    day_of_month for monthly and yearly; month_of_year for yearly. anchor is
    due (keep the schedule) or completed (measure from when the last one was
    finished). until is YYYY-MM-DD. The card shows the current rule and the
    new one. Stopping keeps the task and every occurrence already made. To
    make a NEW task that repeats, use create_task with repeat instead."""
    tid, task = await _task(task_id)
    current = ((await get(f"/projects/tasks/{tid}/recurrence")) or {}).get("rule")
    if stop:
        if not current:
            return f"{_ref(task)} does not repeat."
        if not await _confirm(
            title="Stop repeating this task?",
            detail=_ref(task),
            context=_fields_block(
                {"task": _ref(task), "rule": _rule_text(current), "after": "does not repeat"}
            ),
        ):
            return _not_confirmed()
        await delete(f"/projects/tasks/{tid}/recurrence")
        return f"{_ref(task)} no longer repeats. Existing occurrences stay.\n  full_id: {tid}"
    clock = await _member_clock()
    days, note = _weekly_days(freq, weekdays, current, task.get("due_at"), clock)
    built = _build_rule(
        freq, interval, days, day_of_month, month_of_year, anchor, until, max_occurrences,
        today=clock[0],
    )
    if isinstance(built, str):
        return built
    rule = built
    card = {"task": _ref(task), "rule": _rule_text(rule)}
    if note:
        card["repeat day"] = f"{note}. Decline if you meant another day."
    before = {"rule": _rule_text(current)} if current else None
    if not await _confirm(
        title="Repeat this task?" if not current else "Change how this task repeats?",
        detail=f"{_ref(task)} · {_rule_text(rule)}",
        context=_fields_block(card, before=before),
    ):
        return _not_confirmed()
    saved = (await put(f"/projects/tasks/{tid}/recurrence", rule)) or {}
    return f"{_ref(task)} now repeats {_rule_text(saved.get('rule') or rule)}.\n  full_id: {tid}"


# ── The member's own: a private capture, and the overlay ─────────────────────


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def create_personal_task(
    title: str, notes: str = "", due: str = "", context: str = "", next_action: str = "",
    block_start: str = "", block_end: str = "",
) -> str:
    """Capture a PRIVATE task into the member's own personal project,
    assigned to them. Nobody else can see it. due is YYYY-MM-DD. context
    is a GTD context such as @office. To share it later, move_task it into
    a team project. Archive is the undo.
    block_start and block_end put it on the member's calendar as a time
    block, YYYY-MM-DD HH:MM in their own zone: "block 8:30 to 10:30 for the
    call with Sharath" is one call. A task with a block is scheduled, so it
    lands as NEXT, not in the inbox. To block time for a task that exists,
    use set_my_overlay. "Remind me to …" is a reminder, not a task, with or
    without a time: use set_reminder."""
    label = str(title or "").strip()
    if not label:
        return "A task needs a title."
    payload: dict[str, Any] = {"title": label}
    if notes.strip():
        payload["notes"] = notes.strip()
    if due.strip():
        if len(due.strip()) != 10:
            return "due is a date, YYYY-MM-DD."
        payload["due_at"] = due.strip()
    if context.strip():
        payload["context"] = context.strip()
    if next_action.strip():
        payload["next_action"] = next_action.strip()
    given = {"block_start": block_start, "block_end": block_end}
    block: dict[str, Any] = {}
    if str(block_end or "").strip() and not str(block_start or "").strip():
        # The Calendar reads a block by its start, so an end alone shows nowhere.
        return "A block needs block_start. Pass both, or block_start alone."
    if any(str(v or "").strip() for v in given.values()):
        await _overlay_times({k: str(v or "").strip() for k, v in given.items()}, block)
        refusal = _block_refusal(block, {})
        if refusal:
            return refusal
        payload.update(block)
    if not await _confirm(
        title="Capture this private task?",
        detail=data(label),
        context=_fields_block({**payload, "visible to": "you only"}),
    ):
        return _not_confirmed()
    row = await post("/projects/my/tasks", payload)
    lines = ["Captured (private, yours):", *_task_line(row)]
    if block:
        lines.append("  on your calendar: " + " · ".join(
            f"{word} {block[key]}" for word, key in
            (("from", "scheduled_start"), ("to", "scheduled_end")) if key in block))
    return "\n".join(lines)


# ── The member's reminders (WS-66 RM-3, D114) ────────────────────────────────
#
# Spec: ``calendar_events_reminders.md`` §5.8. A reminder is a private nudge
# at a time, with one line of text. It is NOT a task, and it has its own
# table (D114.1). The route finds a reminder by its owner only, so another
# member's reminder is NOT FOUND, and the card is a brake, not the authority.
#
# **Two gates before any card** (``_reminder_gate``). A run with no card
# channel (WhatsApp) refuses, because no reminder act is in
# ``whatsapp_acts.ALLOWED_ACTS`` until RM-9. And with ``CALENDAR_REMINDERS``
# off the routes answer 404, so the tool refuses. Both refusals send the
# model to a private task with a block (``create_personal_task``).
#
# **Act at once (WS-66 RX-2, owner 2026-11-01).** A reminder is private, it
# reaches nobody else, and Undo reverses it. So set, update, resolve, reopen
# and reschedule act at once in a chat that read no outside mail
# (``_reminder_acts_at_once``), and the receipt carries the Undo (the ``undo:``
# line of ``_reminder_receipt``). A chat that read outside mail, a held run, a
# delegated run and a run whose mark is unknown keep the one card through
# ``_confirm``, the one door (``egress.write_must_show_card``). There is no
# general act-at-once seam here: CF-6 stays unbuilt, and only these five tools
# read ``_reminder_acts_at_once``. The promote keeps its card: it is class C
# and lives in ``guarded.py``.
#
# **Time.** The tool resolves it. ``at`` is ISO 8601 with an offset, a wall
# time with no offset read in the member's SAVED zone, or a date and the word
# morning, read at the member's ``day_start_hour`` (``reads.reminder_clock``).
# With no saved zone a wall time is refused, never read as UTC. The reply
# quotes the SAVED row (``reads.saved_when``): the route's ``fire_at`` in the
# route's ``tz``, never the tool's argument. What the model must do next is
# on a line that only the model reads (``reads.for_the_model``).

_REMINDER_KINDS = ("action", "notice")
#: The link kinds whose id is a row UUID (``reminders._UUID_SUBJECTS``).
_REMINDER_UUID_LINKS = frozenset({"task", "crm_contact", "project"})
#: Copies of the route's limits, checked before the card, so a member never
#: approves a card that the route then refuses.
_REMINDER_TITLE_MAX = 200
_REMINDER_ESTIMATE_MAX = 7 * 24 * 60
_REMINDER_LINK_ID_MAX = 200
#: The longest ``in_minutes``: the route's longest snooze, 366 days.
_IN_MINUTES_MAX = 366 * 24 * 60
#: ``update_reminder``'s clear words -> (the fields each one empties, the
#: card line that names it).
_REMINDER_CLEAR: dict[str, tuple[tuple[str, ...], str]] = {
    "notes": (("notes",), "notes"),
    "link": (("subject_kind", "subject_id"), "link"),
    "estimate": (("estimate_minutes",), "estimate_mins"),
}
#: The answers of ``resolve_reminder`` -> the route's ``action``.
_REMINDER_ANSWERS = {"done": "done", "drop": "drop", "dropped": "drop"}
#: What a reply tells the model to say, so the words match the saved row.
#: The member never reads it (``reads.for_the_model``).
QUOTE_THE_TIME = "Tell the member this time and zone exactly as written."
#: ``smart`` lets the route pick the slot (RM-2). Only ``/reschedule`` takes
#: it: the create, the PATCH and the snooze refuse it.
_SMART_REFUSED = (
    "smart lets Metorite pick the time, and only a move takes it: call "
    "reschedule_reminder with snooze no. Give this call a named time."
)


async def _reminder_gate(tool: str) -> str:
    """The refusal of a reminder write before its card, or ``""``.

    First the card channel (``reads.no_card_channel``), which costs no read.
    Then the flag (``reads.reminders_off``), one read of the list route.
    """
    return no_card_channel(tool) or await reminders_off()


async def _reminder_acts_at_once() -> bool:
    """True when a reminder write in this run needs no card (WS-66 RX-2).

    The owner rule: a chat that read outside mail never acts at once. It shows
    the card. ``egress.write_must_show_card`` is the one reader of that rule,
    and it reads the mark of the session as well as ``no_egress``. A chat run
    binds ``no_egress=False`` in a marked chat, so ``no_egress`` alone is not
    enough. Any fault reads as the card. A run with no card channel never gets
    here: ``_reminder_gate`` refused it first.
    """
    try:
        from acb_skills.egress import write_must_show_card

        return not await write_must_show_card()
    except Exception:  # no platform package, or a fault: the card shows
        return False


async def _ask_reminder(title: str, detail: str, context: str) -> bool:
    """``True`` to write: at once in a chat that read no outside mail, else
    after the one card."""
    if await _reminder_acts_at_once():
        return True
    return bool(await _confirm(title=title, detail=detail, context=context))


class _When:
    """A reminder time, resolved before its card.

    ``fire_at`` goes on the wire: ISO 8601 with an offset, or ``smart``.
    ``zone`` is the member's saved zone, or ``None``, and the route stores it
    as ``tz``. ``shown`` is what the card says, from the same instant.
    """

    def __init__(self, fire_at: str, zone: str | None, shown: str) -> None:
        self.fire_at = fire_at
        self.zone = zone
        self.shown = shown

    def card_lines(self) -> dict[str, Any]:
        """The time lines of a card: the time, the zone, and the UTC note.

        A member whose saved zone is exactly UTC may never have chosen it:
        it is the column default. So the card says so, and asks nothing.
        """
        lines: dict[str, Any] = {"when": self.shown}
        if self.zone:
            lines["timezone"] = self.zone
        if self.zone == "UTC":
            lines["note"] = UTC_NOTE
        return lines


async def _reminder_when(
    at: str, in_minutes: Any, *, smart: bool = False, snooze: bool = False,
) -> _When | str:
    """The time of a set or a move, or the refusal the model reads.

    One of ``at`` and ``in_minutes``. A time in the past is refused with the
    member's time now, so the model can pick the next day and say so. With
    *smart*, ``at="smart"`` asks the route to pick the slot (RM-2), and every
    other caller refuses it. With *snooze*, a time past
    :data:`reads.SNOOZE_MAX` is refused, as the route refuses it.
    """
    raw = str(at or "").strip()
    minutes = _int_or_none(in_minutes)
    if raw and minutes:
        return "Give at or in_minutes, not both."
    if not raw and not minutes:
        return "A reminder needs a time: at (a date and a time), or in_minutes."
    if raw.lower() == "smart" and not smart:
        return _SMART_REFUSED
    clock = await reminder_clock()
    zone = clock.zone
    if raw.lower() == "smart":
        return _When("smart", zone, "a time that Metorite picks")
    now = datetime.now(UTC)
    if minutes:
        if not 1 <= minutes <= _IN_MINUTES_MAX:
            return f"in_minutes is 1 to {_IN_MINUTES_MAX}, not {minutes}."
        instant = now + timedelta(minutes=minutes)
    else:
        resolved = resolve_at(raw, zone, clock.day_start)
        if isinstance(resolved, str):
            return resolved
        instant = resolved
    if instant <= now:
        return (
            f"{when_text(instant, zone)} is in the past. It is now "
            f"{when_text(now, zone)}. Name a later time, and tell the member "
            "which day you chose."
        )
    if snooze and instant > now + SNOOZE_MAX:
        return (
            f"A snooze moves a reminder at most {SNOOZE_MAX.days} days ahead, and "
            f"{when_text(instant, zone)} is later. Move it to that time with snooze no."
        )
    return _When(instant.isoformat(), zone, when_text(instant, zone))


def _reminder_link(subject_kind: str, subject_id: str) -> dict[str, Any] | str:
    """The link of §5.1 for the wire, or the refusal: both parts or neither."""
    kind = str(subject_kind or "").strip().lower()
    ident = str(subject_id or "").strip()
    if not kind and not ident:
        return {}
    if not kind or not ident:
        return "A link needs both subject_kind and subject_id, or neither."
    if kind not in SUBJECT_WORDS:
        return f"subject_kind is one of {', '.join(SUBJECT_WORDS)}."
    if kind in _REMINDER_UUID_LINKS:
        ident = uuid_of(ident, "subject_id")
    elif len(ident) > _REMINDER_LINK_ID_MAX:
        return f"subject_id is at most {_REMINDER_LINK_ID_MAX} characters."
    return {"subject_kind": kind, "subject_id": ident}


def _reminder_link_words(kind: Any, ident: Any) -> str:
    """``task 0f8f…``: how a card names a link."""
    if not kind:
        return "none"
    return f"{SUBJECT_WORDS.get(str(kind), str(kind))} {ident}"


def _reminder_title(title: str) -> str:
    """The one line of a reminder, or ``""`` when there is none."""
    return " ".join(str(title or "").split())


def _reminder_estimate(value: Any) -> int | str | None:
    """``estimate_minutes`` for the wire, ``None`` when not given, or the refusal."""
    minutes = _int_or_none(value)
    if minutes is None:
        return None
    if not 1 <= minutes <= _REMINDER_ESTIMATE_MAX:
        return f"estimate_minutes is 1 to {_REMINDER_ESTIMATE_MAX}, not {minutes}."
    return minutes


async def _my_reminder(
    reminder_id: str, *, closed: bool = False,
) -> tuple[str, dict[str, Any] | None, bool]:
    """``(id, row, whole)``: the member's reminder before its card.

    There is no read of one reminder, so this reads the member's list: the
    open states, or with *closed* the ``done`` and the ``dropped`` lists. The
    card names the row it found. ``whole`` is ``False`` when a list held more
    rows than one page, so a row that is not found may still exist. Then the
    card names the id only, and the route decides.
    """
    rid = uuid_of(reminder_id, "reminder_id")
    whole = True
    for state in ("done", "dropped") if closed else ("",):
        params: dict[str, Any] = {"limit": REMINDER_PAGE_MAX}
        if state:
            params["state"] = state
        page = await get(REMINDERS, params) or {}
        rows = page.get("rows") or []
        for row in rows:
            if isinstance(row, dict) and str(row.get("id")) == rid:
                return rid, row, True
        if int(page.get("total") or 0) > len(rows):
            whole = False
    return rid, None, whole


def _reminder_not_found(closed: bool = False) -> str:
    """The refusal for a reminder that is not in the member's own lists."""
    if closed:
        return (
            "You have no done or dropped reminder with this id, so nothing can "
            "reopen. A reminder that became a task cannot reopen.\n"
            + for_the_model("Use list_reminders to find the id.")
        )
    return (
        "You have no open reminder with this id. It is closed, or it is not yours.\n"
        + for_the_model("Use list_reminders to find the id.")
    )


def _reminder_named(row: dict[str, Any] | None) -> str:
    """How a card names the reminder: its title, fenced."""
    if row is None:
        return "a reminder that this read cannot show"
    return data(row.get("title"))


def _reminder_card(row: dict[str, Any] | None) -> dict[str, Any]:
    """The card lines that name an existing reminder."""
    if row is None:
        return {"title": "not readable here, so the card cannot show it"}
    card: dict[str, Any] = {"title": row.get("title") or "", "when": saved_when(row)}
    if row.get("kind"):
        card["kind"] = row["kind"]
    return card


#: What the model says after a write: the receipt card shows the time and the Undo.
_RECEIPT_CARD = "The member sees a receipt card with an Undo, so say it in one short line."
#: What the model says when the route found the same open reminder: no write.
_ALREADY_SET = (
    "This reminder exists, so no second one was set. Say so in one short line, "
    "and do not set it again."
)
#: The fields that the Undo of ``update_reminder`` can put back.
_UNDO_PATCH_FIELDS = frozenset({"title", "kind", "fire_at", "tz"})


def _reminder_was(row: dict[str, Any] | None, payload: dict[str, Any]) -> dict[str, Any]:
    """The stored values that a change replaced, for the Undo on the card."""
    if row is None:
        return {}
    was: dict[str, Any] = {}
    if "title" in payload:
        was["title"] = _reminder_title(str(row.get("title") or ""))
    if "kind" in payload:
        was["kind"] = row.get("kind")
    if "fire_at" in payload:
        was["fire_at"] = row.get("fire_at")
        was["zone"] = row.get("tz") if _valid_zone(row.get("tz")) else None
    return was


def _reminder_receipt(
    head: str, row: dict[str, Any], hint: str = "", *,
    undo: str = "", was: dict[str, Any] | None = None,
) -> str:
    """The reply after a write: the SAVED row, in the route's own words.

    The time is ``saved_when(row)``, so it is the instant and the zone that
    the server stored. It is never the argument the tool was given. The last
    line is for the model only: the member's receipt does not show it.

    The machine lines (``fire_at``, ``zone``, ``task_id``, ``undo`` and
    ``was_*``) are for the receipt card of the app (WS-66 RX-2): it draws
    the exact time, the relative time and the Undo from them. The member
    never reads them. ``undo`` names the way back: ``drop`` (a new reminder),
    ``reschedule`` or ``patch`` (the ``was_*`` values), else no Undo.
    """
    rid = row.get("id")
    if not rid:
        return (
            "The server answered with no reminder id, so this reminder may not be saved.\n"
            + for_the_model("Do not tell the member it is saved. Check with list_reminders.")
        )
    facts = [f"state {row.get('state') or '?'}", f"kind {row.get('kind') or 'action'}"]
    if row.get("important"):
        facts.append("important")
    lines = [
        f"{head}: {data(row.get('title'))} at {saved_when(row)}.",
        "  " + " · ".join(facts) + " · private, yours. A reminder, not a task.",
        f"  reminder_id: {rid}",
    ]
    if row.get("fire_at"):
        lines.append(f"  fire_at: {row['fire_at']}")
    if _valid_zone(row.get("tz")):
        lines.append(f"  zone: {row['tz']}")
    if row.get("subject_kind") == "task" and row.get("subject_id"):
        lines.append(f"  task_id: {row['subject_id']}")
    if undo:
        lines.append(f"  undo: {undo}")
        for key, value in (was or {}).items():
            if value not in (None, ""):
                lines.append(f"  was_{key}: {' '.join(str(value).split())}")
    lines.append(for_the_model(f"{QUOTE_THE_TIME} {hint}".strip()))
    return "\n".join(lines)


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def set_reminder(
    title: str,
    at: str = "",
    in_minutes: int = 0,
    kind: str = "action",
    notes: str = "",
    subject_kind: str = "",
    subject_id: str = "",
    estimate_minutes: int = 0,
    important: str = "",
) -> str:
    """Set a private REMINDER: a nudge to the member at a time, with one
    line of text. Use it for "remind me to …" and "remind me at …". A
    reminder is NOT a task. It is on no task list, and only the member sees
    it. For work to track, use create_personal_task.
    at is the time: YYYY-MM-DD HH:MM in the member's own zone (the tool reads
    the zone they saved), or ISO 8601 with an offset. in_minutes is the
    other way, for "in 20 minutes". "At 5" is 17:00, unless the member says
    morning. A time that has passed is refused with the time now: then take
    the next day, and say so. "Tomorrow morning" with no hour is at
    "YYYY-MM-DD morning": the tool takes the hour the member's day starts.
    When the time is unclear, do not ask first. Save your best guess, and
    say it with one correction: "09:00 tomorrow, or did you mean tonight?".
    When the member gave no time at all, ask for one in one short line,
    and offer two or three times that fit.
    kind is action (the default: the member confirms that they did it) or
    notice (it closes when opened, for a fact such as "the office closes
    early"). subject_kind (task, email_thread, crm_contact, wa_chat or
    project) and subject_id link one object. estimate_minutes is your guess
    of how long the act takes. important is yes or no.
    The reminder is saved at once, and the member sees a receipt with an
    Undo. In a chat that read outside mail, the member answers one card first.
    Always quote the time and the zone of
    the reply exactly, such as "Fri 31 Oct, 09:00 IST". Never say that a
    reminder is set when the reply does not say so. When reminders are not
    on, or this chat cannot ask the member, the reply says so: tell the
    member, and make no task in its place. A task is a different thing, so
    make one only when the member asks for it."""
    gate = await _reminder_gate("set_reminder")
    if gate:
        return gate
    label = _reminder_title(title)
    if not label:
        return "A reminder needs a title: the one line the member reads when it fires."
    if len(label) > _REMINDER_TITLE_MAX:
        return f"A reminder title is at most {_REMINDER_TITLE_MAX} characters."
    kind_word = str(kind or "action").strip().lower()
    if kind_word not in _REMINDER_KINDS:
        return "kind is action or notice."
    link = _reminder_link(subject_kind, subject_id)
    if isinstance(link, str):
        return link
    estimate = _reminder_estimate(estimate_minutes)
    if isinstance(estimate, str):
        return estimate
    flag = _yes_no(important, "important")
    when = await _reminder_when(at, in_minutes)
    if isinstance(when, str):
        return when
    payload: dict[str, Any] = {"title": label, "fire_at": when.fire_at, "kind": kind_word}
    if when.zone:
        payload["tz"] = when.zone
    card: dict[str, Any] = {"title": label, **when.card_lines(), "kind": kind_word}
    if str(notes or "").strip():
        payload["notes"] = card["notes"] = str(notes).strip()
    if link:
        payload.update(link)
        card["link"] = _reminder_link_words(link["subject_kind"], link["subject_id"])
    if estimate is not None:
        payload["estimate_minutes"] = card["estimate_mins"] = estimate
    if flag:
        payload["important"] = card["important"] = True
    card["visible to"] = "you only"
    if not await _ask_reminder(
        title="Set this reminder?", detail=data(label), context=_fields_block(card),
    ):
        return _not_confirmed()
    row = await post(REMINDERS, payload) or {}
    if row.get("already") is True:
        return _reminder_receipt("Reminder already set", row, _ALREADY_SET)
    _act_ran(when=bool(row.get("id")))  # Task 3595: a new reminder, with its id.
    return _reminder_receipt("Reminder set", row, _RECEIPT_CARD, undo="drop")


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def update_reminder(
    reminder_id: str,
    title: str = "",
    at: str = "",
    in_minutes: int = 0,
    kind: str = "",
    notes: str = "",
    subject_kind: str = "",
    subject_id: str = "",
    estimate_minutes: int = 0,
    important: str = "",
    clear: str = "",
) -> str:
    """Change one of the member's OPEN reminders: its title, its time, its
    kind (action or notice), its notes, its link (subject_kind and
    subject_id), estimate_minutes, or important (yes or no). Pass only what
    changes. at and in_minutes take the time as set_reminder does, and a new
    time is a move the member asked for. clear empties notes, link or
    estimate. Pass the reminder_id that list_reminders or set_reminder
    printed. It acts at once, and the receipt has an Undo. Quote the time
    and the zone of the reply exactly."""
    gate = await _reminder_gate("update_reminder")
    if gate:
        return gate
    rid, row, whole = await _my_reminder(reminder_id)
    if row is None and whole:
        return _reminder_not_found()
    words = _reminder_words(title, kind, notes, subject_kind, subject_id)
    if isinstance(words, str):
        return words
    payload, card = words
    refusal = _reminder_extras(estimate_minutes, important, clear, payload, card)
    if refusal:
        return refusal
    if str(at or "").strip() or _int_or_none(in_minutes):
        when = await _reminder_when(at, in_minutes)
        if isinstance(when, str):
            return when
        payload["fire_at"] = when.fire_at
        if when.zone:
            payload["tz"] = when.zone
        card.update(when.card_lines())
    if not payload:
        return "Nothing to change. Pass at least one field."
    shown = card if row is not None else {**_reminder_card(None), **card}
    if not await _ask_reminder(
        title="Change this reminder?",
        detail=_reminder_named(row),
        context=_fields_block(shown, before=_reminder_before(row, card)),
    ):
        return _not_confirmed()
    saved = await patch(f"{REMINDERS}/{rid}", payload) or {}
    # Undo restores the title, the kind and the time. A change to any other
    # field (notes, link, estimate, important) has no Undo on the card.
    restorable = row is not None and set(payload) <= _UNDO_PATCH_FIELDS
    return _reminder_receipt(
        "Reminder changed", saved, _RECEIPT_CARD,
        undo="patch" if restorable else "", was=_reminder_was(row, payload),
    )


def _reminder_words(
    title: str, kind: str, notes: str, subject_kind: str, subject_id: str,
) -> tuple[dict[str, Any], dict[str, Any]] | str:
    """The text half of a change: ``(payload, card)``, or the refusal."""
    payload: dict[str, Any] = {}
    card: dict[str, Any] = {}
    label = _reminder_title(title)
    if len(label) > _REMINDER_TITLE_MAX:
        return f"A reminder title is at most {_REMINDER_TITLE_MAX} characters."
    if label:
        payload["title"] = card["title"] = label
    kind_word = str(kind or "").strip().lower()
    if kind_word and kind_word not in _REMINDER_KINDS:
        return "kind is action or notice."
    if kind_word:
        payload["kind"] = card["kind"] = kind_word
    if str(notes or "").strip():
        payload["notes"] = card["notes"] = notes.strip()
    if str(subject_kind or "").strip() or str(subject_id or "").strip():
        link = _reminder_link(subject_kind, subject_id)
        if isinstance(link, str):
            return link
        payload.update(link)
        card["link"] = _reminder_link_words(link["subject_kind"], link["subject_id"])
    return payload, card


def _reminder_extras(
    estimate_minutes: Any, important: str, clear: str,
    payload: dict[str, Any], card: dict[str, Any],
) -> str:
    """The estimate, the flag and the clear words, into *payload* and *card*.

    ``""`` when they fit, else the refusal. A field set and cleared by one
    call is refused, so the card never shows two values for one field.
    """
    estimate = _reminder_estimate(estimate_minutes)
    if isinstance(estimate, str):
        return estimate
    if estimate is not None:
        payload["estimate_minutes"] = card["estimate_mins"] = estimate
    flag = _yes_no(important, "important")
    if flag is not None:
        payload["important"] = card["important"] = flag
    for word in _split(clear):
        cleared = _REMINDER_CLEAR.get(word.lower())
        if cleared is None:
            return f"clear takes {', '.join(_REMINDER_CLEAR)}, not {data(word)}."
        fields, line = cleared
        if any(f in payload for f in fields):
            return f"{data(word)} is both set and cleared. Pass one or the other."
        for field in fields:
            payload[field] = None
        card[line] = "none"
    return ""


def _reminder_before(row: dict[str, Any] | None, card: dict[str, Any]) -> dict[str, Any] | None:
    """The stored value of each card line, so the card shows old and new.

    ``None`` when the read could not show the row: the card then claims no
    old value that it never read. The UTC note has no old value.
    """
    if row is None:
        return None
    stored = {
        "title": row.get("title"),
        "kind": row.get("kind"),
        "notes": row.get("notes"),
        "link": _reminder_link_words(row.get("subject_kind"), row.get("subject_id")),
        "estimate_mins": row.get("estimate_minutes"),
        "important": row.get("important"),
        "when": saved_when(row),
        "timezone": row.get("tz"),
    }
    return {k: ("none" if v in (None, "") else v) for k, v in stored.items() if k in card}


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def resolve_reminder(reminder_id: str, answer: str = "done") -> str:
    """The member's answer to one of their OPEN reminders: answer is done
    ("I did it") or drop ("forget it"). Either closes it. reopen_reminder
    undoes it. To make the reminder a task, use promote_reminder. Pass the
    reminder_id that list_reminders or set_reminder printed."""
    word = _REMINDER_ANSWERS.get(str(answer or "").strip().lower())
    if word is None:
        return "answer is done or drop. To make it a task, use promote_reminder."
    gate = await _reminder_gate("resolve_reminder")
    if gate:
        return gate
    rid, row, whole = await _my_reminder(reminder_id)
    if row is None and whole:
        return _reminder_not_found()
    card = {**_reminder_card(row), "undo": "reopen the reminder"}
    if not await _ask_reminder(
        title="Mark this reminder done?" if word == "done" else "Drop this reminder?",
        detail=_reminder_named(row),
        context=_fields_block(card),
    ):
        return _not_confirmed()
    saved = await post(f"{REMINDERS}/{rid}/resolve", {"action": word}) or {}
    head = "Done" if word == "done" else "Dropped"
    return _reminder_receipt(head, saved, "reopen_reminder undoes this answer.")


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def reopen_reminder(reminder_id: str) -> str:
    """Undo a done or a drop: the reminder is open again, in the state it
    had before the answer. A reminder that became a task (promote_reminder)
    cannot reopen. Pass the reminder_id of the done or dropped reminder."""
    gate = await _reminder_gate("reopen_reminder")
    if gate:
        return gate
    rid, row, whole = await _my_reminder(reminder_id, closed=True)
    if row is None and whole:
        return _reminder_not_found(closed=True)
    if row is not None and row.get("resolution") == "promoted":
        return "This reminder became a task, so it cannot reopen. The task is the record now."
    card = {**_reminder_card(row), "reopens": "it goes back to its state before the answer"}
    if not await _ask_reminder(
        title="Reopen this reminder?", detail=_reminder_named(row), context=_fields_block(card),
    ):
        return _not_confirmed()
    saved = await post(f"{REMINDERS}/{rid}/reopen") or {}
    return _reminder_receipt("Reopened", saved)


@_annotate(read_only=False, destructive=False, idempotent=False, open_world=False, card_write=True)
async def reschedule_reminder(
    reminder_id: str, at: str = "", in_minutes: int = 0, snooze: str = "",
) -> str:
    """Move one of the member's OPEN reminders to a new time. at takes the
    time as set_reminder does, or in_minutes from now. snooze is yes for
    "later" or "snooze it for an hour": then the time must be within 366
    days, and smart is refused. With no snooze it is a move to a named time.
    at="smart" asks Metorite to pick the next good slot. If the server cannot
    pick one yet, the reply says so and nothing moves: then name a time. It
    acts at once, and the receipt has an Undo. Quote the time and the zone of
    the reply exactly."""
    is_snooze = bool(_yes_no(snooze, "snooze"))
    gate = await _reminder_gate("reschedule_reminder")
    if gate:
        return gate
    rid, row, whole = await _my_reminder(reminder_id)
    if row is None and whole:
        return _reminder_not_found()
    when = await _reminder_when(at, in_minutes, smart=not is_snooze, snooze=is_snooze)
    if isinstance(when, str):
        return when
    payload: dict[str, Any] = {"fire_at": when.fire_at}
    if when.zone:
        payload["tz"] = when.zone
    card = {**_reminder_card(row), **when.card_lines()}
    before = {"when": saved_when(row)} if row is not None else None
    if not await _ask_reminder(
        title="Snooze this reminder?" if is_snooze else "Move this reminder?",
        detail=_reminder_named(row),
        context=_fields_block(card, before=before),
    ):
        return _not_confirmed()
    route = "snooze" if is_snooze else "reschedule"
    try:
        saved = await post(f"{REMINDERS}/{rid}/{route}", payload) or {}
    except GatewayRefusal as exc:
        if when.fire_at == "smart" and exc.status == 422:
            return (
                "The server cannot pick a time yet, so nothing moved."
                + (f"\nGateway said: {data(exc.detail)}" if exc.detail else "")
                + "\n" + for_the_model("Name a time, and move the reminder there.")
            )
        raise
    return _reminder_receipt(
        "Moved" if not is_snooze else "Snoozed", saved, _RECEIPT_CARD,
        undo="reschedule" if row is not None else "", was=_reminder_was(row, payload),
    )


#: The dispositions that reopen a finished task on the board when stated
#: (D77 choice 3, `personal.OPEN_DISPOSITIONS`): only the actionable ones.
#: SOMEDAY, REFERENCE and PROJECT file a finished task without reopening it.
_REOPENING = frozenset({"INBOX", "NEXT", "WAITING"})

#: DONE is refused by `set_my_overlay`, not routed. Its card is about the
#: member's own triage (manifest class B on /personal); a shared completion
#: behind that card would move the board without asking about the board.
#: `complete` has its own card and asks.
_DONE_REFUSAL = (
    "DONE is not your own triage any more: a task is done when its shared "
    "lane is done (D77). Use complete to finish it for everyone."
)


def _overlay_disposition(disposition: str) -> tuple[str | None, str | None]:
    """``(state, refusal)`` for the disposition argument. Both None when the
    caller passed none."""
    if not disposition.strip():
        return None, None
    state = disposition.strip().upper()
    if state not in DISPOSITIONS:
        return None, f"disposition is one of {', '.join(DISPOSITIONS)}."
    if state == "DONE":
        return None, _DONE_REFUSAL
    return state, None


def _overlay_card(
    payload: dict[str, Any], task: dict[str, Any], unread: str,
) -> dict[str, Any]:
    """What the confirmation card says the write will do.

    ⚠️ D77: an actionable disposition (INBOX, NEXT, WAITING) on a FINISHED
    task reopens it for everybody (`personal.reopen_if_closed`), so "your
    overlay only" would be false. SOMEDAY, REFERENCE and PROJECT do not.
    The task read this tool already made carries `completed_at`, which
    `apply_status_transition` keeps equal to "the lane is closed".
    """
    reopens = bool(task.get("completed_at")) and payload.get("disposition") in _REOPENING
    scope = (
        "reopens the task on the board, then sets your overlay"
        if reopens else "your overlay only"
    )
    card: dict[str, Any] = {**payload, "scope": scope}
    if unread:
        card["current triage"] = unread
    return card


#: ``set_my_overlay``'s argument -> the overlay field it sets, for the times
#: and the flags of WS-46 P7 (G15). The member's word is the key (§7.2).
_OVERLAY_TIMES = {
    "block_start": "scheduled_start",
    "block_end": "scheduled_end",
    "actual_start": "actual_start",
    "actual_end": "actual_end",
    "waiting_since": "delegated_at",
}
_OVERLAY_FLAGS = {"flexible": "flexible", "hard_date": "is_hard_date", "deep_work": "deep_work"}
#: The clear words -> the overlay fields each one empties.
_OVERLAY_CLEAR = {
    "context": ("context",),
    "energy": ("energy",),
    "next_action": ("next_action",),
    "block": ("scheduled_start", "scheduled_end"),
    "actual": ("actual_start", "actual_end"),
    "flexible": ("flexible",),
    "hard_date": ("is_hard_date",),
    "deep_work": ("deep_work",),
    "waiting_on": ("waiting_on",),
    "expected_by": ("expected_by",),
}
#: Every argument the overlay builder takes, so ``bulk_update``'s ``personal``
#: object is refused by name for a key the single tool does not take.
OVERLAY_ARGUMENTS = (
    "disposition", "context", "energy", "next_action", "two_minute",
    *_OVERLAY_TIMES, *_OVERLAY_FLAGS, "waiting_on", "expected_by", "todays_focus", "clear",
)
_NAIVE_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?$")


def _instant(value: str, what: str, zone: str) -> str:
    """A time the member gave -> the ISO instant the route stores.

    ``2026-10-07 14:00`` is a time in the member's own zone (WS-46 P7), as the
    Calendar shows it. A time with an offset or a ``Z`` is kept as given. A
    date alone is refused: a block or an actual time is a time of day.
    """
    raw = str(value or "").strip()
    if _NAIVE_TIME.match(raw):
        local = datetime.fromisoformat(raw.replace(" ", "T"))
        return local.replace(tzinfo=ZoneInfo(zone)).isoformat()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        parsed = None
    if parsed is None or parsed.tzinfo is None or len(raw) <= 10:
        raise GatewayRefusal(
            f"{what} is a date and a time, YYYY-MM-DD HH:MM in your own zone, not {data(raw)}."
        )
    return parsed.isoformat()


def _expected_by(value: str) -> str:
    """The promised date, ``YYYY-MM-DD``, as the Tasks app's date picker
    sends it (``ItemDetail.tsx``)."""
    raw = str(value or "").strip()
    if _date_of(raw) is None or len(raw) != 10:
        raise GatewayRefusal(f"expected_by is a date, YYYY-MM-DD, not {data(raw)}.")
    return raw


async def _waiting_person(value: str) -> dict[str, Any]:
    """``{name, email}`` for the person the member waits on: the shape the
    Tasks app's Delegate dialog stores (``lens.ts`` ``lensDelegateItem``)."""
    email = await _resolve_assignee_name(value)
    if email.startswith("agent:"):
        raise GatewayRefusal("waiting_on is a person. An agent is assigned, not chased.")
    names = ((await get("/projects/people/names", {"emails": email})) or {}).get("names") or {}
    name = next((str(v) for k, v in names.items() if str(k).lower() == email), "")
    return {"name": name or email.split("@", 1)[0], "email": email}


def _block_refusal(values: dict[str, Any], mine: dict[str, Any]) -> str:
    """The route's merged-row check (``personal._reject_impossible_block``),
    said before the card: a block ends after it starts."""
    def at(key: str) -> datetime | None:
        raw = values[key] if key in values else mine.get(key)
        try:
            return datetime.fromisoformat(str(raw).replace("Z", "+00:00")) if raw else None
        except ValueError:
            return None

    start, end = at("scheduled_start"), at("scheduled_end")
    if start and end and start.tzinfo and end.tzinfo and end <= start:
        return "block_end must be after block_start."
    return ""


async def _overlay_values(args: dict[str, Any], mine: dict[str, Any]) -> dict[str, Any] | str:
    """The overlay body for *args*, keyed by ``set_my_overlay``'s argument
    names, or the refusal. One builder for the single tool and for
    ``bulk_update``'s ``personal`` action, so the two refuse the same words.

    *mine* is the member's current overlay, or ``{}``. It decides the block
    check and nothing else.
    """
    unknown = sorted(set(args) - set(OVERLAY_ARGUMENTS))
    if unknown:
        return f"The overlay takes {', '.join(OVERLAY_ARGUMENTS)}, not {', '.join(unknown)}."
    given = {k: "" if v is None else str(v).strip() for k, v in args.items()}
    values = _overlay_words(given)
    if isinstance(values, str):
        return values
    await _overlay_times(given, values)
    if given.get("waiting_on"):
        values["waiting_on"] = await _waiting_person(given["waiting_on"])
        # Migration 188: a chase has a since-when. The Delegate dialog
        # stamps now, and so does the chat, unless the member gave one. A
        # chase of the same person keeps its age (review round 1): the age
        # is the column a person scans before a nudge.
        if not _same_chase(values["waiting_on"], mine):
            values.setdefault(
                "delegated_at", datetime.now(UTC).replace(microsecond=0).isoformat()
            )
    if given.get("expected_by"):
        values["expected_by"] = _expected_by(given["expected_by"])
    # WS-MDC CC-2 (D-MD-3): today's focus is the member's own today, from the
    # same read as every other day this tool guesses. The route holds the cap.
    # The same read says if the org has today's focus, so an org without it
    # gets a refusal here, before any card. The route refuses a clear too.
    todays_focus = _yes_no(given.get("todays_focus", ""), "todays_focus")
    if todays_focus is not None:
        day = await _focus_day()
        if day is None:
            return TODAYS_FOCUS_OFF
        values["focus_on"] = day.isoformat() if todays_focus else None
    refusal = _clear_into(values, given.get("clear", ""), _OVERLAY_CLEAR)
    return refusal or _block_refusal(values, mine) or values


#: The answer while ``TODAY_RULE_ORGS`` does not hold the org. The tool makes
#: no card. The words follow the route's 403 (``today_rule.FOCUS_OFF_MESSAGE``).
TODAYS_FOCUS_OFF = (
    "Today's focus is not on for your organization yet. Nothing was changed. Put a "
    "block for the task on your calendar to plan it for today."
)


async def _focus_day() -> date | None:
    """The member's today for a focus mark, or ``None`` when the org has no
    today's focus. The tool never reads the flag. ``GET /projects/my/today``
    says ``today_rule``, and only an explicit ``True`` counts, so an older
    gateway means "off". A failed read is raised, and no card shows."""
    row = await get("/projects/my/today")
    if not isinstance(row, dict) or row.get("today_rule") is not True:
        return None
    return clock_of(row)[0] or _today()


def _same_chase(person: dict[str, Any], mine: dict[str, Any]) -> bool:
    """Does the member already wait on *person*, with a since-when stored?"""
    stored = mine.get("waiting_on") if isinstance(mine.get("waiting_on"), dict) else {}
    email = str(stored.get("email") or "").lower()
    return bool(email) and email == person.get("email") and bool(mine.get("delegated_at"))


def _overlay_words(given: dict[str, str]) -> dict[str, Any] | str:
    """The triage words and the yes-or-no flags of the overlay, or the refusal."""
    values: dict[str, Any] = {}
    state, refusal = _overlay_disposition(given.get("disposition", ""))
    if refusal:
        return refusal
    if state:
        values["disposition"] = state
    for key in ("context", "next_action"):
        if given.get(key):
            values[key] = given[key]
    if given.get("energy"):
        level = given["energy"].lower()
        if level not in ENERGIES:
            return f"energy is one of {', '.join(ENERGIES)}."
        values["energy"] = level
    for arg, field in {"two_minute": "is_two_minute", **_OVERLAY_FLAGS}.items():
        flag = _yes_no(given.get(arg, ""), arg)
        if flag is not None:
            values[field] = flag
    return values


async def _overlay_times(given: dict[str, str], values: dict[str, Any]) -> None:
    """The times of the overlay into *values*. A time with no offset is in
    the member's own zone, read only when a time needs it (WS-46 P7). A
    ``waiting_since`` may be a date alone, as the Tasks app keeps it."""
    asked = [arg for arg in _OVERLAY_TIMES if given.get(arg)]
    if not asked:
        return
    _day, zone, _label = await _member_clock()
    for arg in asked:
        raw = given[arg]
        if arg == "waiting_since" and len(raw) == 10 and _date_of(raw):
            values[_OVERLAY_TIMES[arg]] = raw
        else:
            values[_OVERLAY_TIMES[arg]] = _instant(raw, arg, zone)


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def set_my_overlay(
    task_id: str,
    disposition: str = "",
    context: str = "",
    energy: str = "",
    next_action: str = "",
    estimate_mins: int = 0,
    two_minute: str = "",
    block_start: str = "",
    block_end: str = "",
    flexible: str = "",
    hard_date: str = "",
    actual_start: str = "",
    actual_end: str = "",
    deep_work: str = "",
    waiting_on: str = "",
    waiting_since: str = "",
    expected_by: str = "",
    todays_focus: str = "",
    clear: str = "",
) -> str:
    """Set the member's OWN triage of a task: disposition (INBOX, NEXT,
    WAITING, SOMEDAY, PROJECT, REFERENCE, TRASH), context (@office), energy
    (low, medium, high), two_minute (yes or no). clear empties fields:
    context, energy, next_action. DONE is refused here: completion is the
    task's shared lane (D77), so finish a task with complete. INBOX,
    NEXT or WAITING on a finished task reopens it for the board. defer sets a
    date. The estimate is the TASK's, shared with the board since D77: set
    it with update_task, not here.
    The member's own time for the task, which nobody else sees:
    block_start and block_end are a block on their calendar, YYYY-MM-DD
    HH:MM in their own zone. flexible (yes or no) says the block may move,
    and hard_date (yes or no) says the date may not. actual_start and
    actual_end are when the work really started and ended. deep_work (yes or
    no) marks focus work. waiting_on is the person (name or email) the
    member waits on. waiting_since is when the wait began, and it is now
    when not given. expected_by (YYYY-MM-DD) is the date that person
    promised. clear also takes block, actual, flexible, hard_date, deep_work,
    waiting_on and expected_by. todays_focus (yes or no) marks the task as one of
    today's focus tasks, or removes the mark. A day holds a few marks, and a
    full day refuses a new one until the member removes a mark."""
    tid, task = await _task(task_id)
    unread = ""
    try:
        mine = await get(f"/projects/my/tasks/{tid}")
    except GatewayRefusal:
        # The lens lists what is assigned to the member or in their personal
        # project (personal.py `MY_TASKS_FROM`). The overlay route accepts
        # any VISIBLE task, so a triage may exist that this read cannot see.
        # The card must not claim "None →" for a value it never read.
        mine = {}
        unread = "not readable here — the task is not in your lens, so the card cannot show it"
    if _int_or_none(estimate_mins) is not None:
        # D77: one estimate, on the task. Refused by name rather than
        # dropped, so the model learns where it goes.
        return ("The estimate is the task's own since D77, shared with the "
                "board and People capacity. Set it with update_task "
                "(estimate_mins).")
    given = {
        "disposition": disposition, "context": context, "energy": energy,
        "next_action": next_action, "two_minute": two_minute, "block_start": block_start,
        "block_end": block_end, "flexible": flexible, "hard_date": hard_date,
        "actual_start": actual_start, "actual_end": actual_end, "deep_work": deep_work,
        "waiting_on": waiting_on, "waiting_since": waiting_since, "expected_by": expected_by,
        "todays_focus": todays_focus, "clear": clear,
    }
    payload = await _overlay_values(given, mine if isinstance(mine, dict) else {})
    if isinstance(payload, str):
        return payload
    if not payload:
        return "Nothing to change. Pass at least one field."
    before = {key: (mine or {}).get(key) for key in payload}
    card = _overlay_card(payload, task, unread)
    if "delegated_at" in card and not waiting_since.strip():
        # The since-when that the tool stamps is the moment of the call. The
        # card says "now", so a WhatsApp Confirm rebuilds the same card
        # (WS-47 WAC-4b). The write still sends the stamped instant.
        card["delegated_at"] = "now"
    # WS-47 WAC-4b: the card names the task by number and title. It binds
    # the task's id, so a Confirm can never write to another task.
    _bind_card_facts(task_id=tid)
    if not await _confirm(
        title="Update your triage of this task?",
        detail=_ref(task),
        context=_fields_block(card, before=None if unread else before),
    ):
        return _not_confirmed()
    row = await patch(f"/projects/tasks/{tid}/personal", payload)
    facts = [f"{k} {data(row.get(k))}" for k in payload if row.get(k) not in (None, "", False)]
    return (
        f"Your triage of {_ref(task)}: {' · '.join(facts) if facts else 'cleared'}."
        f"\n  full_id: {tid}"
    )


# ── The GitHub repository of a project (WS-SF SF-7a, task 4380) ─────────────

#: ``owner/name``, as GitHub writes a repository.
_REPOSITORY = re.compile(r"\A[A-Za-z0-9._-]{1,100}/[A-Za-z0-9._-]{1,100}\Z")
_LINK_LEAD = (
    "Issues of this repository then default to this project. With its issues off and "
    "no intake project, this project becomes its intake. A link does not turn the "
    "issues on."
)
_UNLINK_LEAD = (
    "Each task stays, and the issues still arrive. This project stops being their default."
)


@_annotate(read_only=False, destructive=False, idempotent=True, open_world=False, card_write=True)
async def set_project_github_repo(project_id: str, repository: str = "") -> str:
    """Link a project to one GitHub repository, or clear its link. repository
    is owner/name, and an empty one clears the link. Issues of a linked
    repository default to that project. A link does not turn the issues on.
    The member needs the right to manage integrations."""
    pid, node = await _node(project_id)
    wanted = str(repository or "").strip()
    if wanted and not _REPOSITORY.match(wanted):
        return "repository is owner/name, as GitHub writes it. Nothing changed."
    path = f"/projects/nodes/{pid}/github-repo"
    held = str((((await get(path)) or {}).get("repository") or {}).get("full_name") or "")
    name = data(node.get("name"))
    if not wanted and not held:
        return f"{name} has no GitHub repository. Nothing changed."
    if wanted and held:
        if held.casefold() == wanted.casefold():
            return f"{name} already links to {data(held)}. Nothing changed."
        return (
            f"{name} already links to {data(held)}. Nothing changed. Clear that link "
            "first, with an empty repository."
        )
    shown = wanted or held
    if not await _confirm(
        title="Link this GitHub repository?" if wanted else "Unlink this GitHub repository?",
        detail=f"{data(shown)} · {_brief(node.get('name'))}",
        context=_fields_block(
            {"project": name, "repository": shown},
            lead=_LINK_LEAD if wanted else _UNLINK_LEAD,
        ),
    ):
        return _not_confirmed()
    if not wanted:
        await delete(path)
        return f"Unlinked {data(held)} from {name}. Each task stays.\n  project_id: {pid}"
    row = ((await put(path, {"full_name": wanted})) or {}).get("repository") or {}
    issues = (
        "Its issues are on." if row.get("issues_enabled")
        else "Its issues are off, so none arrive until someone turns them on."
    )
    return (
        f"Linked {data(row.get('full_name') or wanted)} to {name}. {issues}"
        f"\n  project_id: {pid}"
    )


__all__ = [  # noqa: RUF022 — S2 first, then S2b, the way the spec lists them
    "add_subtasks",
    "assign",
    "comment",
    "complete",
    "create_project",
    "create_task",
    "defer",
    "link_tasks",
    "move_task",
    "report_save",
    "unarchive_task",
    "unlink_tasks",
    "update_project",
    "update_task",
    "watch",
    # S2b
    "create_field",
    "create_personal_task",
    "create_status",
    "create_tag",
    "create_type",
    "edit_comment",
    "set_my_overlay",
    "set_recurrence",
    "update_field",
    "update_status",
    "update_tag",
    "update_type",
    # WS-57 TR-3
    "add_task_ref",
    "remove_task_ref",
    # WS-66 RM-3 (D114), the member's reminders
    "set_reminder",
    "update_reminder",
    "resolve_reminder",
    "reopen_reminder",
    "reschedule_reminder",
    # WS-SF SF-7a (task 4380)
    "set_project_github_repo",
]
