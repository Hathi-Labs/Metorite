"""The plan card of Projects that the member edits (WS-39 EM-5).

Spec: ``project-docs/specs/project_management_app.md`` §13.10.7, rules 4, 5 and
8 (task 7177). Dark behind ``PROJECTS_PLAN_VIEW_ORGS``
(``acb_common.plan_view_flag.plan_view_on``).

**What it is.** The card of ``propose_plan`` with ``into_project_id`` draws each
milestone as a form: its name, date, outcome, tasks and checks. The member
changes them and presses "Create all". It is the edit card of
``acb_skills.task_card`` (EAC-1) with a second kind, :data:`PLAN`, and it uses
the same frame, key and decoder. ``ask_tools.request_confirmation`` picks the
parser by the kind.

**What the answer can hold.** ``APPROVE {"edit": {"kind": "plan",
"milestones": [...], "tasks": [...]}}``. Each row carries the ``key`` that the
form gave it, or ``""`` for a row that the member added. :func:`parse_plan_answer`
is strict and fails closed. Each of these reads as NO answer:

* a key that the form did not give, or a key twice
* an extra field, such as an id, an owner or a project
* a changed row of work that exists (``fixed``)
* a text over its limit, a control character, or a bad date
* a date outside the years of the plan door, or the same check twice
* an outcome or a check on a card with ``contract`` false (the org has no
  ``EPIC_CONTRACT_ORGS``)
* a plan with no work left

So the answer never names a person, a task id or a project. The tool keeps
those of its own card, and the member can only take a row off.

**A late answer** writes nothing, as for EAC-1:
``task_card.is_late_edit_answer`` reads only the shape. A plain late
``APPROVE`` writes the original plan once.

This module does no I/O and never imports ``skill_projects``. Fences (R7):
``tests/unit/test_plan_edit_card.py`` and
``tests/unit/test_milestone_chat_r8.py`` (R8).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from acb_skills.memory_tools import run_member_address
from acb_skills.task_card import (
    DESCRIPTION_MAX,
    EDIT_ANSWER_PREFIX,
    EDIT_KEY,
    _decoded,
    _is_date,
    _one_line,
    _text,
)

#: The kind of the form, and of the answer.
PLAN = "plan"

#: The caps of the plan door (``plan_apply.MAX_*`` and
#: ``epic_contract.MAX_CHECKS``). ``test_plan_edit_card.py`` holds them equal.
MAX_MILESTONES = 10
MAX_TASKS = 100
MAX_CHECKS = 7
NAME_MAX = 300
TITLE_MAX = 300
OUTCOME_MAX = 500
CHECK_MAX = 300
#: The years that the plan door takes (``plan_apply.MIN_YEAR`` and ``MAX_YEAR``).
MIN_YEAR, MAX_YEAR = 1900, 2999
#: The read-only line of a row ("Asha · due 3 Feb"), and the text of the project.
FACTS_MAX = 500
#: What a task row of the form holds and the answer does not.
_SHOWN_KEYS = frozenset({"fixed", "facts", "owner", "after", "description"})
#: The longest answer that is read. A plan of the caps with normal texts is far
#: below it, and ``task_card.MAX_TASK_EDIT_ANSWER`` is above it, so the late
#: route knows each answer of this card.
MAX_PLAN_ANSWER = 200_000

_MILESTONE_KEYS = frozenset({"key", "name", "date", "outcome", "checks", "tasks"})
_TASK_KEYS = frozenset({"key", "title"})


@dataclass(frozen=True)
class PlanEditTask:
    #: The key of the form, or ``""`` for a row that the member added.
    key: str
    title: str


@dataclass(frozen=True)
class PlanEditMilestone:
    key: str
    name: str
    date: str
    outcome: str
    checks: tuple[str, ...]
    tasks: tuple[PlanEditTask, ...]


@dataclass(frozen=True)
class PlanEdit:
    """The plan as the member left it. It is truthy, so a tool reads it as an
    approve. ``responder`` is the session member who answered."""

    milestones: tuple[PlanEditMilestone, ...]
    tasks: tuple[PlanEditTask, ...]
    responder: str


# ── The rows: one check for the form and for the answer ─────────────────────


def _task_ok(row: Any) -> bool:
    return (
        isinstance(row, dict) and set(row) == _TASK_KEYS
        and _one_line(row["key"], 128, empty=True)
        and _one_line(row["title"], TITLE_MAX, empty=False)
    )


def _day_ok(value: Any) -> bool:
    """``""`` or a date that the plan door takes."""
    return _is_date(value) and (not value or MIN_YEAR <= int(value[:4]) <= MAX_YEAR)


def _checks_ok(checks: Any) -> bool:
    """The door refuses the same check twice, so an answer with it is none."""
    return (
        isinstance(checks, list) and len(checks) <= MAX_CHECKS
        and all(_one_line(c, CHECK_MAX, empty=False) for c in checks)
        and len({c.strip().casefold() for c in checks}) == len(checks)
    )


def _milestone_ok(row: Any) -> bool:
    return (
        isinstance(row, dict) and set(row) == _MILESTONE_KEYS
        and _one_line(row["key"], 128, empty=False)
        and _one_line(row["name"], NAME_MAX, empty=False)
        and _day_ok(row["date"])
        and _one_line(row["outcome"], OUTCOME_MAX, empty=True)
        and _checks_ok(row["checks"])
        and isinstance(row["tasks"], list) and all(_task_ok(t) for t in row["tasks"])
    )


def _plan_ok(milestones: Any, tasks: Any) -> bool:
    """True when each row has its shape and the plan keeps the caps."""
    if not isinstance(milestones, list) or not isinstance(tasks, list):
        return False
    if len(milestones) > MAX_MILESTONES or not all(_milestone_ok(m) for m in milestones):
        return False
    if not all(_task_ok(t) for t in tasks):
        return False
    rows = [*tasks, *(t for m in milestones for t in m["tasks"])]
    keys = [m["key"] for m in milestones] + [t["key"] for t in rows if t["key"]]
    return len(rows) <= MAX_TASKS and len(set(keys)) == len(keys)


# ── The form ─────────────────────────────────────────────────────────────────


def _bare_task(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"key": row["key"], "title": row["title"]}


def _bare(row: Mapping[str, Any]) -> dict[str, Any]:
    return {**{k: row[k] for k in _MILESTONE_KEYS - {"tasks", "checks"}},
            "checks": list(row["checks"]), "tasks": [_bare_task(t) for t in row["tasks"]]}


def clean_plan_form(form: Any) -> dict[str, Any]:
    """The form of a plan card, checked, as a new dict.

    ``{kind, project, contract, milestones, tasks}``. ``contract`` is false for
    an org with no outcome and no checks. A milestone is the answer row with
    ``fixed``, which marks work that exists.

    A task is the answer row with ``fixed`` and four read-only values. The
    client draws each one, so the card holds all that the press saves:
    ``facts`` is one line, ``description`` is the whole text, ``owner`` is the
    address, and ``after`` is the keys of the tasks that it waits for.

    No value is cut. A value over its limit raises ``ValueError`` before any
    card is drawn, and the caller then shows the plain card."""
    bad = ValueError("a plan form holds each value of the card, in its limits")
    if not isinstance(form, Mapping) or set(form) != {
            "kind", "project", "contract", "milestones", "tasks"}:
        raise bad
    if form["kind"] != PLAN or type(form["contract"]) is not bool or not _one_line(form["project"], FACTS_MAX, empty=False):
        raise bad
    try:
        milestones = [
            {**_bare(m), "fixed": m["fixed"], "tasks": [_form_task(t) for t in m["tasks"]]}
            for m in form["milestones"]
        ]
        tasks = [_form_task(t) for t in form["tasks"]]
        bare = [_bare(m) for m in milestones]
        good = (all(set(m) == _MILESTONE_KEYS | {"fixed"} for m in form["milestones"])
                and all(type(m["fixed"]) is bool for m in milestones)
                and _plan_ok(bare, [_bare_task(t) for t in tasks])
                and (form["contract"] or not any(m["outcome"] or m["checks"] for m in bare)))
    except (KeyError, TypeError, AttributeError):
        raise bad from None
    rows = [*tasks, *(t for m in milestones for t in m["tasks"])]
    if not good or not all(t["key"] for t in rows):
        raise bad
    keys = {t["key"] for t in rows}
    if any(set(t["after"]) - keys for t in rows):
        raise bad
    from acb_skills.hidden_text import holds_hidden

    if holds_hidden([form["project"], milestones, tasks]):
        # Task 7477: the answer sends the texts back, so the form can show no sign
        # in the place of a hidden character. The plain card shows it.
        raise bad
    return {"kind": PLAN, "project": form["project"], "contract": form["contract"],
            "milestones": milestones, "tasks": tasks}


def _form_task(row: Mapping[str, Any]) -> dict[str, Any]:
    if set(row) != _TASK_KEYS | _SHOWN_KEYS or type(row["fixed"]) is not bool:
        raise TypeError("a task row of a plan form")
    if not (_one_line(row["facts"], FACTS_MAX, empty=True)
            and _one_line(row["owner"], FACTS_MAX, empty=True)
            and _text(row["description"], DESCRIPTION_MAX)
            and isinstance(row["after"], list)
            and all(isinstance(k, str) for k in row["after"])):
        raise TypeError("the read-only values of a task row")
    return {**row, "after": list(row["after"])}


# ── The answer ───────────────────────────────────────────────────────────────


def _keeps_the_form(form: Mapping[str, Any], milestones: list[Any], tasks: list[Any]) -> bool:
    """True when each key is one of the form at its own place, and each row of
    work that exists is as the form showed it."""
    shown = {m["key"]: m for m in form["milestones"]}

    def tasks_ok(sent: list[Any], own: list[Any]) -> bool:
        known = {t["key"]: t for t in own}
        return all(
            not t["key"] or (t["key"] in known and (
                not known[t["key"]]["fixed"] or t["title"] == known[t["key"]]["title"]))
            for t in sent
        )

    for row in milestones:
        was = shown.get(row["key"])
        if was is None or not tasks_ok(row["tasks"], was["tasks"]):
            return False
        if not form["contract"] and (row["outcome"] or row["checks"]):
            return False
        if was["fixed"] and any(row[k] != was[k] for k in ("name", "date", "outcome", "checks")):
            return False
    return tasks_ok(tasks, form["tasks"])


def _holds_work(form: Mapping[str, Any], milestones: list[Any], tasks: list[Any]) -> bool:
    fixed = {m["key"] for m in form["milestones"] if m["fixed"]}
    return bool(tasks) or any(m["tasks"] or m["key"] not in fixed for m in milestones)


def parse_plan_answer(answer: Any, responder: Any, form: Mapping[str, Any]) -> PlanEdit | None:
    """The member's plan, or None when *answer* is no edit of *form*.

    THE parser of the kind :data:`PLAN`. See the module text for what it
    refuses. *form* is the form of the card (:func:`clean_plan_form`), never an
    echo of the answer. *responder* is the session member who answered, which
    the gateway sets. A plain ``APPROVE`` is no edit: the card gate reads it
    before it calls this."""
    who = responder.strip().lower() if isinstance(responder, str) else ""
    if run_member_address(who) is None:
        return None
    raw = answer if isinstance(answer, str) else ""
    if len(raw) > MAX_PLAN_ANSWER:
        return None
    raw = raw.strip()
    if raw[:len(EDIT_ANSWER_PREFIX)].upper() != EDIT_ANSWER_PREFIX:
        return None
    body = _decoded(raw[len(EDIT_ANSWER_PREFIX):])
    if not isinstance(body, dict) or set(body) != {EDIT_KEY}:
        return None
    plan = body[EDIT_KEY]
    if not isinstance(plan, dict) or set(plan) != {"kind", "milestones", "tasks"}:
        return None
    milestones, tasks = plan["milestones"], plan["tasks"]
    if (plan["kind"] != PLAN or not _plan_ok(milestones, tasks)
            or not _keeps_the_form(form, milestones, tasks)
            or not _holds_work(form, milestones, tasks)):
        return None
    return PlanEdit(
        milestones=tuple(
            PlanEditMilestone(
                key=m["key"], name=m["name"], date=m["date"], outcome=m["outcome"],
                checks=tuple(m["checks"]),
                tasks=tuple(PlanEditTask(t["key"], t["title"]) for t in m["tasks"]))
            for m in milestones),
        tasks=tuple(PlanEditTask(t["key"], t["title"]) for t in tasks),
        responder=who,
    )


__all__ = [
    "CHECK_MAX",
    "MAX_CHECKS",
    "MAX_MILESTONES",
    "MAX_PLAN_ANSWER",
    "MAX_TASKS",
    "NAME_MAX",
    "OUTCOME_MAX",
    "PLAN",
    "TITLE_MAX",
    "PlanEdit",
    "PlanEditMilestone",
    "PlanEditTask",
    "clean_plan_form",
    "parse_plan_answer",
]
