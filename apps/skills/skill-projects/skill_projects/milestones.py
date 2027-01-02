"""The chat half of the milestones of a project (WS-39 EM-5, task 7177).

Spec: ``project-docs/specs/project_management_app.md`` §13.10.7. Dark behind
``PROJECTS_PLAN_VIEW_ORGS`` (``acb_common.plan_view_flag.plan_view_on``).

**The same two tools, wider.** :func:`propose_plan` and :func:`get_plan` here
have the names of ``forms.propose_plan`` and ``reads.get_plan``. The agent
module picks one of each pair when it builds (:func:`for_this_org`), so no run
holds two plan tools. With the flag off, a run holds the tools of before, byte
for byte.

* :func:`propose_plan` takes ``into_project_id`` and ``milestones``. With an
  ``into_project_id``, it shows ONE card, and one press calls the plan door
  (``POST /projects/plan/apply``) with the values of the card. With none, it is
  the tool of before, because a new project keeps its path of today.
* :func:`get_plan` takes ``project_id``: the milestones of a project, with the
  state that the SERVER computed. No state is worked out here.

**The rules of the write.**

1. The model never relays the values. The answer of the card comes from
   ``plan_edit_card.parse_plan_answer``, and this file builds the call from it.
2. The answer names no person, no task id and no project. They come from the
   card, so an edit can only take them off.
3. A person joins the project only after a second card that names them. The
   names come from the refusal of the door, never from the model.
4. The card shows all that the press saves, and it never cuts a text. The
   project, each description and each person is on it.
5. One press has one key, and a retry of a broken connection sends it again.
   A card is pressed once, and a late approve is spent once (HRD-22), so no
   second press exists.

**Text of other people** goes to the model only inside ``data()``: each title,
each ``line`` of a state and each refusal of the door.

Fences: ``tests/unit/test_milestone_chat.py`` and
``tests/unit/test_milestone_chat_r8.py`` (R8).
"""
from __future__ import annotations

import json
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import httpx
from acb_common.epic_contract_flag import epic_contracts_on
from acb_common.plan_view_flag import plan_view_on

from skill_projects import client as _client
from skill_projects import forms, reads
from skill_projects.client import (
    GatewayRefusal,
    NeedsAccess,
    data,
    get,
    post,
    resolve_task_refs,
    uuid_of,
)
from skill_projects.priority import priority_fields
from skill_projects.reads import legend
from skill_projects.writes import (
    _access_lines,
    _act_ran,
    _address_check,
    _bind_card_facts,
    _confirm,
    _fields_block,
    _fits_on_card,
    _held_chat,
    _join_rows,
    _not_confirmed,
    _project_ref,
    _reach_rows,
    _resolve_assignee,
    _task,
    _vocab,
    agent_assignee_refusal_as_text,
    is_team_space,
)

#: The caps of the plan door (``plan_apply.MAX_*``). The card says each refusal
#: before it shows. ``tests/unit/test_milestone_chat.py`` pins them equal.
MAX_MILESTONES = 10
MAX_TASKS = 100
MAX_LINKS = 100
MAX_AFTER = 20
MAX_CHECKS = 7
MIN_YEAR, MAX_YEAR = 1900, 2999
MAX_MINUTES = 2_147_483_647
#: ``epic_contract.MAX_OUTCOME_CHARS`` and ``MAX_CHECK_CHARS``.
MAX_OUTCOME_CHARS = 500
MAX_CHECK_CHARS = 300

NOTHING = "Nothing was saved."
SPLIT = f"Split it into two plans. {NOTHING}"

_MILESTONE_FIELDS = frozenset({"milestone_id", "name", "date", "outcome", "checks", "tasks"})
_TASK_FIELDS = frozenset({
    "task_id", "key", "title", "description", "owner", "start", "due", "effort_mins",
    "after", "phase", "level", "important", "leveraged",
    # The sort score of the plan for a new project. Nothing stores it.
    "impact", "urgency", "effort", "priority",
})
_CLOSED = frozenset({"done", "cancelled"})


class _Stop(Exception):
    """The plan cannot go on a card. The text is the answer of the tool."""


# ── The plan that the model sent ─────────────────────────────────────────────


@dataclass
class _TaskRow:
    #: OUR key of the row (``task-3``). The door never sees a key of the model,
    #: because a key of the model can hold a character that the door refuses.
    key: str
    title: str
    #: The id of a task that exists, or "".
    task_id: str = ""
    owner: str = ""
    start: str = ""
    due: str = ""
    effort_mins: int | None = None
    description: str = ""
    phase: str = ""
    flags: dict[str, bool] = field(default_factory=dict)
    after: list[str] = field(default_factory=list)
    #: The name of the milestone that an old task leaves, or "".
    leaves: str = ""
    #: The key that the model gave the row, or "". Only ``after`` reads it.
    said_key: str = ""


@dataclass
class _Milestone:
    key: str
    name: str
    #: The id of a milestone that exists, or "".
    milestone_id: str = ""
    date: str = ""
    outcome: str = ""
    checks: list[str] = field(default_factory=list)
    tasks: list[_TaskRow] = field(default_factory=list)


@dataclass
class _Plan:
    milestones: list[_Milestone]
    tasks: list[_TaskRow]

    @property
    def rows(self) -> list[_TaskRow]:
        return [*(t for m in self.milestones for t in m.tasks), *self.tasks]

    @property
    def new_rows(self) -> list[_TaskRow]:
        return [t for t in self.rows if not t.task_id]


def _line(value: Any) -> str:
    return " ".join(str(value or "").split())


def _key(value: Any) -> str:
    """A key of the model. The number 0 is a key too."""
    return "" if value is None else " ".join(str(value).split())


def _body_text(value: Any) -> str:
    """A description, as the card can draw it: the line breaks stay, and no
    other control character does. The press saves this same text."""
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u2028", "\n").replace("\u2029", "\n")
    return "".join(
        c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc").strip()


def _json_list(raw: Any, what: str) -> list[Any]:
    if isinstance(raw, str):
        if not raw.strip():
            return []
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raise _Stop(f"{what} is a JSON list. {NOTHING}") from None
    if not isinstance(raw, list) or not all(isinstance(r, dict) for r in raw):
        raise _Stop(f"{what} is a JSON list of objects. {NOTHING}")
    return raw


def _known(row: dict[str, Any], fields: frozenset[str], what: str) -> None:
    extra = sorted(set(row) - fields)
    if extra:
        raise _Stop(f"{what} takes no {data(', '.join(extra))}. It takes "
                    f"{', '.join(sorted(fields))}. {NOTHING}")


def _day(value: Any, what: str) -> str:
    text = _line(value).split("T")[0]  # a date, or the date of an ISO stamp
    if not text:
        return ""
    try:
        day = date.fromisoformat(text)
    except ValueError:
        raise _Stop(f"{what} is a date, YYYY-MM-DD, or empty. {NOTHING}") from None
    if not MIN_YEAR <= day.year <= MAX_YEAR:
        raise _Stop(f"{what} is a date in the years {MIN_YEAR} to {MAX_YEAR}. {NOTHING}")
    return day.isoformat()


def _texts(value: Any) -> list[str]:
    """A list of short texts, from a JSON list or from lines."""
    rows = value if isinstance(value, list) else str(value or "").splitlines()
    return [text for text in (_line(r) for r in rows) if text]


async def _read_task(row: dict[str, Any], n: int, in_milestone: bool) -> _TaskRow:
    _known(row, _TASK_FIELDS, "A task")
    if _line(row.get("task_id")):
        if not in_milestone:
            raise _Stop("A task that exists goes under a milestone, not in tasks. " + NOTHING)
        if set(row) - {"task_id"}:
            raise _Stop("A task that exists takes task_id alone. A plan does not edit it. "
                        + NOTHING)
        tid = uuid_of(await resolve_task_refs(_line(row["task_id"])), "task_id")
        return _TaskRow(key=f"old-{n}", title="", task_id=tid)
    title = _line(row.get("title"))
    if not title:
        raise _Stop(f"Task {n} needs a title. {NOTHING}")
    start, due = _day(row.get("start"), "start"), _day(row.get("due"), "due")
    if start and due and start > due:
        raise _Stop(f"Task {data(title)} starts after its due date. {NOTHING}")
    mins = row.get("effort_mins")
    if mins not in (None, "") and (isinstance(mins, bool) or not str(mins).strip().isdigit()):
        raise _Stop(f"effort_mins of {data(title)} is a whole number of minutes. {NOTHING}")
    if mins not in (None, "") and int(mins) > MAX_MINUTES:
        raise _Stop(f"effort_mins of {data(title)} is too large. {NOTHING}")
    spoken = row.get("priority")
    level = row.get("level") or (
        spoken if isinstance(spoken, str) and not spoken.strip().isdigit() else "")
    flags = priority_fields(priority=str(level or ""), important=row.get("important", ""),
                            leveraged=row.get("leveraged", ""))
    if isinstance(flags, str):
        raise _Stop(flags)
    out: dict[str, bool] = {}
    if "importance" in flags:
        from acb_common.priority import important_from_importance

        out["important"] = bool(important_from_importance(flags["importance"]))
    if "leveraged" in flags:
        out["leveraged"] = bool(flags["leveraged"])
    after = row.get("after")
    after = after if isinstance(after, list) else _key(after).split(",")
    return _TaskRow(
        key=f"task-{n}", said_key=_key(row.get("key")), title=title, owner=_line(row.get("owner")),
        start=start, due=due, effort_mins=int(mins) if mins not in (None, "") else None,
        description=_body_text(row.get("description")), phase=_line(row.get("phase")),
        flags=out, after=[k for k in map(_key, after) if k],
    )


async def _read_plan(milestones: Any, tasks: Any) -> _Plan:
    """The plan of the call, with its shape checked. Nothing is asked of the
    project yet."""
    made: list[_Milestone] = []
    count = 0
    for index, row in enumerate(_json_list(milestones, "milestones"), start=1):
        _known(row, _MILESTONE_FIELDS, "A milestone")
        one = _Milestone(key=f"milestone-{index}", name=_line(row.get("name")),
                         date=_day(row.get("date"), "The date of a milestone"),
                         outcome=_line(row.get("outcome")), checks=_texts(row.get("checks")))
        if _line(row.get("milestone_id")):
            if one.name or one.date or one.outcome or one.checks:
                raise _Stop("A milestone that exists takes milestone_id and tasks only. " + NOTHING)
            one.milestone_id = uuid_of(
                await resolve_task_refs(_line(row["milestone_id"])), "milestone_id")
        elif not one.name:
            raise _Stop(f"Milestone {index} needs a name. {NOTHING}")
        for sent in _json_list(row.get("tasks") or [], "The tasks of a milestone"):
            count += 1
            one.tasks.append(await _read_task(sent, count, True))
        made.append(one)
    loose: list[_TaskRow] = []
    for sent in _json_list(tasks, "tasks"):
        count += 1
        loose.append(await _read_task(sent, count, False))
    plan = _Plan(made, loose)
    _own_links(plan)
    _check_shape(plan)
    return plan


def _own_links(plan: _Plan) -> None:
    """Turn each key of the model in ``after`` into our key of that row. A row
    with no key answers to our own key, if no other row took that word."""
    rows = plan.new_rows
    said = [t.said_key for t in rows if t.said_key]
    if len(set(said)) != len(said):
        raise _Stop(f"Two tasks have the same key. Give each task its own key. {NOTHING}")
    ours = {t.key: t.key for t in rows if not t.said_key}
    ours.update({t.said_key: t.key for t in rows if t.said_key})
    for t in rows:
        for blocker in t.after:
            if ours.get(blocker, t.key) == t.key:
                raise _Stop(f"Task {data(t.title)} waits for {data(blocker)}, and no other task "
                            f"of the plan has that key. {NOTHING}")
        t.after = list(dict.fromkeys(ours[k] for k in t.after))


def _check_shape(plan: _Plan) -> None:
    """The caps of the door in plain words, and the rules of the rows."""
    rows = plan.rows
    if not rows and all(m.milestone_id for m in plan.milestones):
        raise _Stop("The plan holds no work. Give at least one milestone or one task. " + NOTHING)
    if len(plan.milestones) > MAX_MILESTONES:
        raise _Stop(f"That is {len(plan.milestones)} milestones. One plan holds at most "
                    f"{MAX_MILESTONES}. {SPLIT}")
    if len(rows) > MAX_TASKS:
        raise _Stop(f"That is {len(rows)} tasks. One plan holds at most {MAX_TASKS}. {SPLIT}")
    for m in plan.milestones:
        if len(m.checks) > MAX_CHECKS:
            raise _Stop(f"{data(m.name)} has {len(m.checks)} checks. A milestone holds at most "
                        f"{MAX_CHECKS}. {NOTHING}")
        if len({c.casefold() for c in m.checks}) != len(m.checks):
            raise _Stop(f"{data(m.name)} has the same check twice. {NOTHING}")
        if len(m.outcome) > MAX_OUTCOME_CHARS or any(len(c) > MAX_CHECK_CHARS for c in m.checks):
            raise _Stop(f"An outcome has at most {MAX_OUTCOME_CHARS} characters, and a check has "
                        f"at most {MAX_CHECK_CHARS}. {NOTHING}")
        if (m.outcome or m.checks) and not epic_contracts_on():
            # The door answers 404 to it, and that comes after the press.
            raise _Stop("This organization does not have the outcome and the checks of a "
                        "milestone yet. Send the plan again with no outcome and no checks, and "
                        f"tell the member. {NOTHING}")
    if plan.milestones and any(t.phase for t in rows):
        raise _Stop("A plan with a milestone takes no phase, because the milestone is the "
                    f"group. Put each task in its milestone. {NOTHING}")
    old = [t.task_id for t in rows if t.task_id]
    homes = [m.milestone_id for m in plan.milestones if m.milestone_id]
    if len(set(old)) != len(old) or len(set(homes)) != len(homes):
        raise _Stop(f"The plan names one task or one milestone twice. {NOTHING}")
    links = sum(len(t.after) for t in rows)
    if links > MAX_LINKS or any(len(t.after) > MAX_AFTER for t in rows):
        raise _Stop(f"One task waits for at most {MAX_AFTER} tasks, and one plan holds at most "
                    f"{MAX_LINKS} links. {SPLIT}")
    loop = forms._block_cycle([{"key": t.key, "after": t.after} for t in plan.new_rows])
    if loop:
        titles = {t.key: t.title for t in rows}
        raise _Stop("These tasks wait for each other, so none could start: "
                    + ", ".join(data(titles[k]) for k in loop) + f". {NOTHING}")


# ── What the project says before the card ────────────────────────────────────


def _same(a: Any, b: Any) -> bool:
    return _line(a).casefold() == _line(b).casefold()


async def _check_against(plan: _Plan, pid: str, view: dict[str, Any]) -> None:
    """Each rule of the door that the project answers now, so that the card
    never shows an act that the door refuses. It also fills the names of the
    work that exists."""
    known = {str(m.get("id")): m for m in view.get("milestones") or []}
    for one in plan.milestones:
        if one.milestone_id:
            row = known.get(one.milestone_id)
            if row is None or str(row.get("project_id")) != pid:
                raise _Stop(f"That milestone is not in this project. {NOTHING}")
            if row.get("category") in _CLOSED:
                raise _Stop(f"{data(row.get('title'))} is closed. Pick an open milestone, or "
                            f"make a new one. {NOTHING}")
            one.name = _line(row.get("title"))
            continue
        for mid, row in known.items():
            if (_same(row.get("title"), one.name) and row.get("category") not in _CLOSED
                    and str(row.get("project_id")) == pid):
                raise _Stop(
                    f"An open milestone here has the name {data(one.name)}. Ask the member if "
                    # In the sentence, and never on a line of its own: a card reads
                    # a line ``<kind>_id: <uuid>`` as the receipt of a done write.
                    f"the tasks go into it. To add to it, send milestone_id {mid} with the tasks. "
                    f"{NOTHING}")
    if any(t.task_id for m in plan.milestones for t in m.tasks):
        goals = {str(t.get("id")) for t in await _vocab(pid, "types") if t.get("is_goal")}
        for one in plan.milestones:
            for task in one.tasks:
                if task.task_id:
                    await _check_old(task, one, pid, known, goals)


async def _check_old(
    task: _TaskRow, home: _Milestone, pid: str, known: dict[str, Any], goals: set[str],
) -> None:
    _tid, row = await _task(task.task_id)
    title = data(row.get("title"))
    task.title = _line(row.get("title"))
    if str(row.get("project_id")) != pid:
        raise _Stop(f"{title} is in another project. Move it to this project first. {NOTHING}")
    if task.task_id in known:
        raise _Stop(f"{title} is a milestone. A milestone never sits in a milestone. {NOTHING}")
    if str(row.get("type_id") or "") in goals:
        raise _Stop(f"{title} is a Goal. A Goal never sits in a milestone. {NOTHING}")
    if row.get("archived_at"):
        raise _Stop(f"{title} is archived. Restore it first. {NOTHING}")
    parent = str(row.get("parent_task_id") or "")
    if not parent:
        return
    if parent not in known:
        raise _Stop(f"{title} is a subtask of another task. Move it out first. {NOTHING}")
    if parent != home.milestone_id:
        task.leaves = _line(known[parent].get("title"))


# ── The card ─────────────────────────────────────────────────────────────────


def _facts(row: _TaskRow, owners: dict[str, str], titles: dict[str, str] | None) -> str:
    """The read-only line of a row, in plain words. With no *titles*, it leaves
    out what the task waits for and its description: the form holds those two
    in values of their own, so they follow what the member removes."""
    parts: list[str] = []
    if row.task_id:
        parts.append(f"already here, moves out of {row.leaves}" if row.leaves else "already here")
    if row.owner:
        parts.append(owners[row.owner])
    if row.start:
        parts.append(f"starts {row.start}")
    if row.due:
        parts.append(f"due {row.due}")
    if row.effort_mins:
        parts.append(f"{row.effort_mins} min")
    if row.flags.get("important"):
        parts.append("important")
    if row.flags.get("leveraged"):
        parts.append("leveraged")
    if row.phase:
        parts.append(f"phase {row.phase}")
    if titles is None:
        return " · ".join(parts)
    if row.after:
        parts.append("waits for " + ", ".join(titles[k] for k in row.after))
    if row.description:
        parts.append(row.description)
    return " · ".join(parts)


def _form(plan: _Plan, project: str, owners: dict[str, str]) -> Any:
    """The form of the card that the member edits, or None when a value does
    not fit it. The card then shows its lines, and Approve saves them. It never
    cuts a value, because the press saves the whole one."""
    from acb_skills.plan_edit_card import PLAN, clean_plan_form

    def task(row: _TaskRow) -> dict[str, Any]:
        return {"key": row.key, "title": row.title, "fixed": bool(row.task_id),
                "facts": _line(_facts(row, owners, None)), "owner": owners.get(row.owner, ""),
                "after": list(row.after), "description": row.description}

    try:
        return clean_plan_form({
            "kind": PLAN, "project": project, "contract": epic_contracts_on(),
            "milestones": [
                {"key": m.key, "name": m.name, "date": m.date, "outcome": m.outcome,
                 "checks": m.checks, "fixed": bool(m.milestone_id),
                 "tasks": [task(t) for t in m.tasks]}
                for m in plan.milestones],
            "tasks": [task(t) for t in plan.tasks],
        })
    except ValueError:
        return None


def _card(plan: _Plan, project: str, owners: dict[str, str], titles: dict[str, str]) -> dict:
    """The whole plan as lines: the body of a card with no form, and what a
    late approve matches on."""
    card: dict[str, Any] = {"project": data(project)}

    def tasks(key: str, rows: list[_TaskRow]) -> None:
        for n, row in enumerate(rows, start=1):
            facts = _facts(row, owners, titles)
            card[f"{key}task {n}"] = data(row.title) + (f" · {data(facts)}" if facts else "")

    for n, one in enumerate(plan.milestones, start=1):
        card[f"milestone {n}"] = data(one.name) + (
            " · already here" if one.milestone_id else f" · by {one.date}" if one.date
            else " · no date yet")
        if one.outcome:
            card[f"milestone {n} outcome"] = data(one.outcome)
        for i, check in enumerate(one.checks, start=1):
            card[f"milestone {n} check {i}"] = data(check)
        tasks(f"milestone {n} ", one.tasks)
    tasks("", plan.tasks)
    return card


async def _warnings(plan: _Plan, owners: dict[str, str]) -> dict[str, Any]:
    """The marks, the hours and the order warnings, from the plan preview of
    before. Only a row with an effort and a due date can be measured."""
    rows = [
        {"key": t.key, "title": t.title, "owner": t.owner, "effort_mins": t.effort_mins,
         "start": t.start or None, "due": t.due, "after": list(t.after)}
        for t in plan.new_rows if t.effort_mins and t.due
    ]
    if not rows:
        return {}
    if len(rows) > forms.MAX_BATCH:
        # The preview takes one batch. A part of the plan with warnings would read
        # as the whole plan, so the card says that it checked none.
        return {"capacity": f"The hours were not checked. One check takes {forms.MAX_BATCH} "
                            f"tasks, and this plan has {len(rows)} with an effort and a due date."}
    keys = {r["key"] for r in rows}
    for row in rows:
        row["after"] = [k for k in row["after"] if k in keys]
    checks, warnings, capacity = forms._capacity(rows, await forms._preview(rows, owners), {})
    out: dict[str, Any] = {}
    for row in rows:
        said = forms._check_line(checks.get(row["key"], {}))
        if said:
            out[f"check {len(out) + 1}"] = f"{data(row['title'])} · {data(said)}"
    if warnings:
        out["dependency warnings"] = " ".join(warnings)
    if any(r["owner"] for r in rows):
        out["capacity"] = forms._with_unassigned(capacity, rows)
    if out:
        out["note"] = forms.WARNS_NOT_BLOCKS
    return out


def _count(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


# ── The answer of the card ───────────────────────────────────────────────────


def _as_left(plan: _Plan, edit: Any) -> _Plan:
    """The plan as the member left it on the card. A key names a row of the
    card, and the row brings its own owner, dates and id. A row with no key is
    new, and it has a title only. A link to a row that is gone goes too."""
    rows = {t.key: t for t in plan.rows}
    own = {m.key: m for m in plan.milestones}
    kept = {t.key for m in edit.milestones for t in m.tasks} | {t.key for t in edit.tasks}
    added = 0

    def task(sent: Any) -> _TaskRow:
        nonlocal added
        if not sent.key:
            added += 1
            while f"added-{added}" in rows:
                added += 1
            return _TaskRow(key=f"added-{added}", title=_line(sent.title))
        was = rows[sent.key]
        return _TaskRow(**{**was.__dict__, "title": _line(sent.title),
                           "after": [k for k in was.after if k in kept]})

    return _Plan(
        [_Milestone(key=m.key, name=_line(m.name), milestone_id=own[m.key].milestone_id,
                    date=m.date, outcome=_line(m.outcome), checks=[_line(c) for c in m.checks],
                    tasks=[task(t) for t in m.tasks])
         for m in edit.milestones],
        [task(t) for t in edit.tasks],
    )


# ── The write ────────────────────────────────────────────────────────────────


def _new_task_body(row: _TaskRow, owners: dict[str, str]) -> dict[str, Any]:
    body: dict[str, Any] = {"key": row.key, "title": row.title}
    for name, value in (
        ("description", row.description), ("assignee", owners.get(row.owner, "")),
        ("start", row.start), ("due", row.due), ("estimate_mins", row.effort_mins),
        ("after", list(row.after)),
    ):
        if value:
            body[name] = value
    return {**body, **row.flags}


def _body(plan: _Plan, pid: str, owners: dict[str, str]) -> dict[str, Any]:
    def task(row: _TaskRow) -> dict[str, Any]:
        return {"task_id": row.task_id} if row.task_id else _new_task_body(row, owners)

    def milestone(one: _Milestone) -> dict[str, Any]:
        if one.milestone_id:
            return {"milestone_id": one.milestone_id, "tasks": [task(t) for t in one.tasks]}
        head = {"name": one.name, "date": one.date, "outcome": one.outcome, "checks": one.checks}
        return {**{k: v for k, v in head.items() if v}, "tasks": [task(t) for t in one.tasks]}

    return {"project_id": pid, "milestones": [milestone(m) for m in plan.milestones],
            "tasks": [task(t) for t in plan.tasks]}


class _Unsure(Exception):
    """The door did not say if the plan is saved. It can be."""


async def _apply(body: dict[str, Any]) -> dict[str, Any]:
    """One call of the door. A broken connection gets ONE more try with the
    same key, so the door answers the saved plan and never makes a second one.

    An answer comes back only with its ``plan_id``. A 2xx with no ``plan_id``,
    a body that is not JSON (``ValueError``) and a body that httpx cannot decode
    (``DecodingError``, a ``RequestError`` and no ``TransportError``) are
    :class:`_Unsure`. They are answers, so they get no second try.

    A :class:`GatewayRefusal` leaves here only when it proves that no write
    ran: a 4xx to the first try, or no request at all. The door raises each 4xx
    inside its one transaction or before it, and that rolls back
    (``core.transient_as_409`` too). Every other failure is :class:`_Unsure`:

    * A 5xx proves nothing. A bare 500 can come after the commit, and a 503
      ``db_busy`` too: ``db_busy.is_db_unavailable`` also names a connection
      that the server dropped DURING a call, and the commit is a call. So no
      busy answer is a clean refusal.
    * After a broken first try, each refusal of the second one proves nothing.
      The first call can still run, and commit after it."""
    try:
        return await _post_plan(body)
    except httpx.TransportError:
        pass
    except (httpx.RequestError, ValueError) as exc:
        raise _Unsure from exc
    except GatewayRefusal as exc:
        if (exc.status or 0) >= 500:
            raise _Unsure from exc
        raise
    try:
        return await _post_plan(body)
    except (httpx.RequestError, ValueError, GatewayRefusal) as exc:
        raise _Unsure from exc


async def _post_plan(body: dict[str, Any]) -> dict[str, Any]:
    """The answer of the door, when it names the plan that it saved."""
    answer = await post("/projects/plan/apply", body)
    if not isinstance(answer, dict) or not answer.get("plan_id"):
        raise _Unsure
    return answer


def _refused(exc: GatewayRefusal) -> str:
    """The refusal of the door in its own words. It can hold a task title, so
    the model reads it as data."""
    return (f"{NOTHING} Metorite said: {data(exc.detail or 'the plan was refused')}\n"
            "Tell the member the reason in plain words.")


async def _save(plan: _Plan, pid: str, project: str, owners: dict[str, str]) -> str:
    """Save the plan of the pressed card. A person who cannot open the project
    needs a second card that names them (rule 5)."""
    # The Undo is of the whole plan, so it goes on the receipt of the plan card
    # and never on the receipt of the access card.
    card = _pressed_card()
    # One press, one key (§13.10.5 rule 3).
    body = {**_body(plan, pid, owners), "idempotency_key": f"chat-{uuid.uuid4()}"}
    try:
        try:
            answer = await _apply(body)
        except NeedsAccess as asked:
            people = [str(p.get("email") or "") for p in asked.people if p.get("email")]
            if not people:
                return _refused(asked)
            _bind_card_facts(project_id=pid, people=people)
            named = ", ".join(
                f"{p.get('name')} ({p['email']})" if p.get("name") else str(p["email"])
                for p in asked.people if p.get("email"))
            if not await _confirm(
                # This press also saves the plan, and the park line of a reply
                # names the act by the title of its last card.
                title="Save this plan and let these people join the project?"
                if len(people) > 1
                else "Save this plan and let this person join the project?",
                detail=f"They have a task in the plan and cannot open {data(project[:120])} yet.",
                context=_fields_block({"joins the project": data(named),
                                       "project": data(project)}),
                own=True,
            ):
                return f"{NOTHING} {_not_confirmed()}"
            answer = await _apply({**body, "confirm_access": people})
    except GatewayRefusal as exc:
        return _refused(exc)
    except _Unsure:
        # ``unknown:`` with ``stopped:`` is the partial receipt of the chat. No
        # line is ``project_id: <uuid>``, because a card reads that as done. The
        # card draws a link from the ``link:`` line.
        return (f"unknown: row 1 the plan for {data(project)} may or may not be saved.\n"
                "stopped: Metorite did not confirm the save.\n"
                f"  link: {_plan_link(pid)}\n"
                f"Call get_plan with project_id {pid} before you try again.")
    _act_ran()
    undo = await _offer_undo(str(answer["plan_id"]), card)
    return _receipt(answer, project, pid, undo)


def _plan_link(pid: str) -> str:
    return f"/projects?project={pid}&view=plan"


def _pressed_card() -> Any:
    """The card that the member just pressed, or None with no chat."""
    try:
        from acb_skills.ask_tools import approved_card
    except ImportError:  # pragma: no cover — platform package absent in isolation
        return None
    return approved_card()


async def _offer_undo(plan_id: str, card: Any) -> bool:
    """Undo on the receipt of *card*, and whether the offer went out. The
    browser calls ``/projects/plan/undo`` under the member's own session.
    Nothing here writes."""
    try:
        from acb_skills.ask_tools import UNDO_PLAN, publish_card_undo
    except ImportError:  # pragma: no cover — platform package absent in isolation
        return False
    return card is not None and await publish_card_undo(UNDO_PLAN, plan_id, None, card=card)


def _receipt(answer: dict[str, Any], project: str, pid: str, undo: bool) -> str:
    """The short answer (rule 6): what the plan holds, a link and the ids."""
    tasks = [t for t in answer.get("tasks") or [] if isinstance(t, dict)]
    moved = [t for t in answer.get("moved") or [] if isinstance(t, dict)]
    said: list[str] = []
    ids: list[str] = []
    for one in answer.get("milestones") or []:
        mine = [t for t in [*tasks, *moved] if t.get("milestone_id") == one.get("id")]
        name = data(one.get("title"))
        if one.get("made"):
            said.append(f"{name} has {_count(len(mine), 'task')}.")
        elif mine:
            said.append(f"{_count(len(mine), 'task')} went into {name}.")
        ids.append(f"  milestone_id: {one.get('id')}")
    loose = [t for t in tasks if not t.get("milestone_id")]
    if loose:
        said.append(f"{data(project)} has {_count(len(loose), 'new task')}.")
    left = sorted({str(t["moved_from"].get("title")) for t in moved if t.get("moved_from")})
    if left:
        said.append("Moved from " + ", ".join(data(t) for t in left) + ".")
    if answer.get("unchanged"):
        said.append(f"{_count(len(answer['unchanged']), 'task')} was there before."
                    if len(answer["unchanged"]) == 1
                    else f"{len(answer['unchanged'])} tasks were there before.")
    if answer.get("members_added"):
        said.append(f"{_count(len(answer['members_added']), 'person').replace('persons', 'people')}"
                    " joined the project.")
    return "\n".join([
        "Done. " + " ".join(said),
        "Say this in one or two short sentences, with a link named Open the plan."
        + (" The card offers Undo for 24 hours." if undo else ""),
        f"  link: {_plan_link(pid)}",
        f"  plan_id: {answer.get('plan_id')}",
        *ids,
    ])


# ── The tools ────────────────────────────────────────────────────────────────


@agent_assignee_refusal_as_text
async def propose_plan(
    name: str = "",
    tasks: str = "",
    parent_project_id: str = "",
    description: str = "",
    risks: str = "",
    into_project_id: str = "",
    milestones: str = "",
) -> str:
    """Propose milestones and tasks as ONE editable card, and save them when
    the member presses it. The one plan tool.

    IN A PROJECT THAT EXISTS: send into_project_id (a full_id from
    projects_tree) with milestones, tasks or both. A milestone is a result
    that needs several tasks, usually by a date. A member may say epic.
    milestones is a JSON list of {name, date?, outcome?, checks?, tasks?}, or
    {milestone_id, tasks} to add to an open one. date is YYYY-MM-DD, or left
    out for no date yet. outcome is one sentence. checks are the Done when
    lines, at most 7. Leave both out when your rules say so. tasks of a milestone is a list of
    {title, key?, description?, owner?, start?, due?, effort_mins?, after?,
    level?, important?, leveraged?}, or {task_id} for a task that exists. The
    argument tasks holds the new tasks in no milestone. Only the title is
    needed. after lists the keys of the tasks that must finish first. A plan
    with a milestone takes no phase. At most 10 milestones. The whole plan
    must also fit on one card of about 4,000 characters: about 50 tasks with
    short titles, and fewer with descriptions. Split a larger plan. Call
    get_plan with project_id first, and never make a second milestone for a
    result that is there. The member edits the card and presses it, and that
    saves the plan. Never ask in text before it, and never send the values
    again after it.

    FOR A NEW PROJECT: send name and tasks, with no into_project_id and no
    milestones. tasks is a JSON list of {key, title, owner?, effort_mins,
    start?, due, after?, phase?, level?, important?, leveraged?, impact?,
    urgency?, effort?}. Each task needs a title, an effort and a due date.
    phase is an optional group name of the card. It makes no task and no
    milestone, and nothing stores it. parent_project_id is the full_id of the
    project that the new one goes in, or empty for a new space. risks is the
    three ways the plan fails, one per line. Milestones come after the project
    exists.

    owner is an email or a name. Leave it empty when the member gives none, and
    do not ask."""
    if not into_project_id.strip():
        if milestones.strip():
            return ("A milestone goes in a project that exists. Send into_project_id, the "
                    "full_id of the project. For a new project, make the project first. " + NOTHING)
        return await forms.propose_plan(name, tasks, parent_project_id, description, risks)
    if parent_project_id.strip():
        return ("Send into_project_id or parent_project_id, not both. into_project_id is the "
                "project that the work goes in. " + NOTHING)
    if not _client.current_user_email():
        return "No member asks for this, so no card can show. " + NOTHING
    try:
        return await _propose(into_project_id, milestones, tasks)
    except _Stop as stop:
        return str(stop)


async def _propose(into_project_id: str, milestones: str, tasks: str) -> str:
    plan = await _read_plan(milestones, tasks)
    pid, _ = await _project_ref(into_project_id)
    node = await get(f"/projects/nodes/{pid}")
    project = _line(node.get("name"))
    # The door refuses both, so the member never sees a card for them.
    if str(node.get("kind") or "") == "folder":
        raise _Stop(f"{data(project)} is a folder. A folder holds projects, not tasks. "
                    f"Pick a project inside it. {NOTHING}")
    if is_team_space(node):
        raise _Stop(f"{data(project)} is a space. A space holds projects, not tasks. "
                    f"Pick a project inside it. {NOTHING}")
    view = (await get(f"/projects/nodes/{pid}/plan")) or {}
    if view.get("archived"):
        raise _Stop(f"{data(project)} is archived. Restore it first. {NOTHING}")
    # A personal tree has no milestone type, except one made by hand.
    if (node.get("personal") and any(not m.milestone_id for m in plan.milestones)
            and not any(row.get("is_epic") for row in await _vocab(pid, "types"))):
        raise _Stop(f"{data(project)} is a personal project, and it holds no milestones. "
                    f"Make the milestone in a team project. {NOTHING}")
    await _check_against(plan, pid, view)
    owners: dict[str, str] = {}
    for row in plan.new_rows:
        if row.owner and row.owner not in owners:
            owners[row.owner] = await _resolve_assignee(row.owner)
    who = sorted(set(owners.values()))
    # The audience before the card (rule 5): a plain member with a new person
    # gets the refusal here, and never sees a card that the door refuses.
    joins = await _join_rows(pid, who)
    strangers, cannot = await _address_check(who)
    titles = {t.key: t.title for t in plan.rows}
    card = {**_card(plan, project, owners, titles), **joins,
            "not in the directory": data(", ".join(strangers)) if strangers else "",
            **_reach_rows(cannot), **await _warnings(plan, owners)}
    held = await _held_chat()
    if held:
        card.update(await _access_lines(pid, who))
    card = {k: v for k, v in card.items() if v}
    if not _fits_on_card(card):
        raise _Stop(f"The plan does not fit on one card ({_count(len(plan.rows), 'task')}). {SPLIT}")
    made = [m for m in plan.milestones if not m.milestone_id]
    _bind_card_facts(project_id=pid, owners=who,
                     milestones=[m.milestone_id for m in plan.milestones if m.milestone_id],
                     tasks=[t.task_id for t in plan.rows if t.task_id])
    counts = [_count(len(made), "new milestone")] if made else []
    if plan.new_rows:
        counts.append(_count(len(plan.new_rows), "new task"))
    old = len(plan.rows) - len(plan.new_rows)
    if old:
        counts.append(f"{_count(old, 'task')} that you have")
    # A held chat shows the plain card, as the edit card of a new task does.
    form = None if held else _form(plan, project, owners)
    answer = await _confirm(
        title="Save this plan?",
        detail=f"{', '.join(counts)} in {data(project[:120])}",
        context=_fields_block(card),
        **({"edit": form} if form is not None else {"own": True}),
    )
    if not answer:
        return _not_confirmed()
    if answer is not True:
        plan = _as_left(plan, answer)
    return await _save(plan, pid, project, owners)


def _state_line(row: dict[str, Any]) -> str:
    """The state that the server computed, in its words. ``line`` can hold the
    title of a task, so it is data."""
    state = row.get("state") if isinstance(row.get("state"), dict) else {}
    word = data(state.get("word")) if state.get("word") else "no state"
    return f"{word}: {data(state['line'])}" if state.get("line") else word


def _milestone_lines(row: dict[str, Any], pid: str) -> list[str]:
    done = row.get("slices") if isinstance(row.get("slices"), dict) else {}
    facts = [f"by {str(row['due_at'])[:10]}" if row.get("due_at") else "no date yet"]
    if done.get("total"):
        facts.append(f"{done.get('done', 0)} of {done['total']} tasks done")
    if row.get("hidden"):
        facts.append(f"{row['hidden']} tasks that this member cannot see")
    if row.get("category") in _CLOSED:
        facts.append(f"closed ({row['category']})")
    if str(row.get("project_id")) != pid:
        facts.append(f"in {data(row.get('project_name'))}")
    out = [f"- {reads._number(row)} {data(row.get('title'))} · {' · '.join(facts)}",
           f"  state: {_state_line(row)}"]
    if row.get("outcome"):
        out.append(f"  outcome: {data(row['outcome'])}")
    out.append(f"  milestone_id: {row.get('id')}")
    return out


async def _project_plan(project_id: str) -> str:
    pid, _ = await _project_ref(project_id)
    node = await get(f"/projects/nodes/{pid}")
    view = (await get(f"/projects/nodes/{pid}/plan")) or {}
    rows = [r for r in view.get("milestones") or [] if isinstance(r, dict)]
    risky = [r for r in rows if (r.get("state") or {}).get("code") in ("late", "at_risk")]
    rest = [r for r in rows if r not in risky]
    out = [legend(), f"Plan of {data(node.get('name'))}: "
                     f"{_count(int(view.get('milestones_total') or len(rows)), 'milestone')}"]
    out.append(f"At risk or late ({len(risky)}):")
    for row in risky:
        out.extend(_milestone_lines(row, pid))
    if not risky:
        out.append("  None. Do not invent one.")
    out.append(f"The other milestones ({len(rest)}):")
    for row in rest:
        out.extend(_milestone_lines(row, pid))
    if view.get("milestones_hidden"):
        out.append(f"Hidden from this member: {view['milestones_hidden']} milestones. Say so.")
    loose = [t for t in view.get("tasks") or [] if isinstance(t, dict)]
    total = int(view.get("tasks_total") or len(loose))
    out.append(f"Tasks in no milestone ({total}):")
    for row in loose:
        status = data(row["status"]) if row.get("status") else "no status"
        out.append(f"- {reads._number(row)} {data(row.get('title'))} · {status}")
        out.append(f"  full_id: {row.get('id')}")
    if total > len(loose):
        out.append(f"  (and {total - len(loose)} more: find_tasks lists them)")
    out.append("The server computed each state. Give its word and its line. Never work out a "
               "state yourself.")
    return "\n".join(out)


async def get_plan(root_task_id: str = "", project_id: str = "") -> str:
    """The plan of a project, or the order of work under one task.

    With project_id (a full_id from projects_tree): the milestones of the
    project, each with its date, its progress and the state that the server
    computed, and the tasks in no milestone. Use it for "What is at risk?",
    "What are the milestones?" and before propose_plan. Relay the state and
    its line. Never work out a state yourself.

    With root_task_id (the full_id of a goal, milestone or task): the order of
    its open slices (tasks with no subtasks) and their blocks links. Use it for
    "What is the plan for X?", "What can start now?", "What is the next task?"
    and "What is on the critical path?". It gives the ready set, the waves, the
    critical path with slack, one finish date, the next slice, the slices held
    by a blocker outside the tree and the number of slices this member cannot
    see. Relay it. Never work out an order, a date or a path yourself, and never
    call the date a forecast. Send one of the two ids."""
    if bool(project_id.strip()) == bool(root_task_id.strip()):
        return "Send project_id for a project, or root_task_id for a task. Send one of the two."
    if project_id.strip():
        return await _project_plan(project_id)
    return await reads.get_plan(root_task_id)


# One name, one risk record: the wide tool carries the hints that the tool of
# before registered. A second ``annotate`` would replace the pinned parameters
# of that name for every org of the process (``tool_annotations``).
for _wide, _base in ((propose_plan, forms.propose_plan), (get_plan, reads.get_plan)):
    _hints = getattr(_base, "__tool_risk__", None)
    if _hints is not None:
        _wide.__tool_risk__ = _hints  # type: ignore[attr-defined]

_WIDE: dict[Any, Callable[..., Any]] = {
    forms.propose_plan: propose_plan, reads.get_plan: get_plan,
}


def for_this_org(fn: Callable[..., Any]) -> Callable[..., Any]:
    """*fn*, or its wide tool while the flag holds the org of this run."""
    wide = _WIDE.get(fn)
    return wide if wide is not None and plan_view_on() else fn


__all__ = ["for_this_org", "get_plan", "propose_plan"]
