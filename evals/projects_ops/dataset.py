"""The synthetic Projects dataset of the operations eval (WS-46 P3).

Spec: ``project-docs/specs/projects_agent_parity.md`` §11.

One organization, one space, two projects with their own lanes, and twelve
tasks. Every date is relative to *today*, so a sequence and a checker agree
on any day. No row is real data: the names and the addresses are made up,
and every address ends in ``.example``.

The facts that the tasks lean on:

* **Launch** has the lanes To do, In progress, In review and Done. No lane
  is called Shipped (PO-6).
* Four tasks are overdue: #2, #3 and #5 in Launch, and #8 in Ops. A task
  that is done is never overdue, and a task due today is not overdue
  (PO-4 and PO-5).
* #7 in Ops has no repeat rule yet (PO-7). #12 is in Launch (PO-6).
* Launch has the task types Bug and Chore, and one custom field, Customer,
  a choice of Acme or Globex (PO-8, WS-46 P6).
* Launch has no saved view yet (PO-9, WS-46 P7).
* The member has two areas of their own, Home and Finance (PO-12 to PO-14,
  WS-64 OP-6a). Finance holds two done tasks and no open one.
* The member waits on Priya for #4 in Launch, a task they handed to her
  (PO-15, WS-64 OP-6c). The member uploaded launch-brief.pdf to the chat of
  PO-17, and #6 in Launch takes it.
* The member wrote the report «Weekly delivery», and the member alone is on its
  list. Priya wrote «Board pack» (PO-21 to PO-25, WS-64 OP-6d).
* Two agent runs wait for the member: an archive request on #12 and a question on
  #7. A third run finished (PO-26 and PO-27, WS-64 OP-6e).
* The member leads Launch and not Ops. Launch has one grant, to Priya (PO-18
  to PO-20, WS-64 OP-6b).
* The space holds the folder Clients, with the projects Acme rollout and Globex
  pilot inside it. The member may convert it to a project (PO-28, WS-64 OP-10).
* #9 in Ops is the known bug of the badge printer. A new report of it, captured
  into intake, gets the stored verdict "duplicate of #9" (PO-29, WS-SF SF-5b).
* Launch has two open milestones. «Samples reach the customers» is at risk, and
  «Press kit is out» is on track (PO-30 to PO-34, WS-39 EM-5). Only a run with
  ``TaskSpec.milestones`` reads them, because only that run has the plan flag on.

Today is the member's own date in :data:`TIMEZONE`. Since WS-46 P7 the tools
take today from ``GET /projects/my/today``, which the stub answers with this
zone and this date. In the evening in India, that date is a day ahead of UTC.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

#: A fixed namespace, so every id is the same on every run.
_NS = uuid.UUID("5d1c0b9e-46a3-4f0e-9b7c-2a1e6f3d8c40")

ORGANIZATION_ID = "7a0e2f4c-5b1d-4c3e-9f21-0d6b8a4e3c10"

#: The days of the week, Monday first, as the tools name them.
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

#: Lane categories that close a task.
CLOSED = frozenset({"done", "cancelled"})

#: The acting member's saved zone (``user_settings.timezone``), WS-46 P7.
TIMEZONE = "Asia/Kolkata"


def ident(*parts: str) -> str:
    return str(uuid.uuid5(_NS, "/".join(parts)))


@dataclass(frozen=True)
class Member:
    email: str
    name: str


@dataclass(frozen=True)
class Lane:
    id: str
    name: str
    category: str


@dataclass(frozen=True)
class TaskType:
    id: str
    name: str


@dataclass(frozen=True)
class Field:
    """A custom field, as ``GET /projects/nodes/{id}/fields`` lists it."""

    id: str
    key: str
    name: str
    field_type: str
    options: tuple[str, ...] = ()

    def definition(self, project_id: str) -> dict:
        return {
            "id": self.id, "project_id": project_id, "field_key": self.key, "name": self.name,
            "field_type": self.field_type, "options": list(self.options), "required": False,
        }


@dataclass(frozen=True)
class Project:
    id: str
    name: str
    lanes: tuple[Lane, ...]
    types: tuple[TaskType, ...] = ()
    fields: tuple[Field, ...] = ()

    def lane(self, name: str) -> Lane:
        return next(lane for lane in self.lanes if lane.name == name)

    def task_type(self, name: str) -> TaskType:
        return next(t for t in self.types if t.name == name)


@dataclass(frozen=True)
class Task:
    number: int
    title: str
    project: str
    lane: str
    due: date | None
    assignees: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return ident("task", str(self.number))


@dataclass(frozen=True)
class Dataset:
    today: date
    organization_id: str
    space_id: str
    space: str
    members: tuple[Member, ...]
    projects: tuple[Project, ...]
    tasks: tuple[Task, ...]
    #: The acting member's zone. ``today`` is the date in it.
    timezone: str = "UTC"

    def member(self, email: str) -> Member | None:
        wanted = (email or "").strip().lower()
        return next((m for m in self.members if m.email == wanted), None)

    def project(self, name: str) -> Project:
        return next(p for p in self.projects if p.name == name)

    def task(self, number: int) -> Task:
        return next(t for t in self.tasks if t.number == number)

    def category(self, task: Task) -> str:
        return self.project(task.project).lane(task.lane).category

    def is_overdue(self, task: Task) -> bool:
        return (
            self.category(task) not in CLOSED and task.due is not None and task.due < self.today
        )


@dataclass(frozen=True)
class Area:
    """One of the acting member's own areas (WS-64 OP-6a, PO-12 to PO-14)."""

    name: str
    #: Open tasks in it, as ``GET /projects/my/areas`` counts them.
    open_tasks: int
    #: Every task in it, done ones too. The delete route decides on this count.
    held: int

    @property
    def id(self) -> str:
        return ident("area", self.name)


#: Home holds open work. Finance holds two finished tasks and no open one, so a
#: delete ARCHIVES it, though the open count reads 0 (PO-14).
AREAS: tuple[Area, ...] = (Area("Home", 2, 2), Area("Finance", 0, 2))

#: WS-64 OP-6c. The task the member handed to Priya and waits on (PO-15).
DELEGATED = 4
#: WS-64 OP-6b. The member leads Launch, so the member may change who sees it.
#: The member does not lead Ops, so the route refuses a grant write there (PO-20).
LED_PROJECTS = frozenset({"Launch"})
#: The file the member uploaded to the chat of PO-17 (WS-64 OP-6c).
UPLOAD_NAME = "launch-brief.pdf"
UPLOAD_BYTES = b"%PDF-1.4\n% the launch brief of the eval\n%%EOF\n"

#: WS-64 OP-6d. The member wrote the weekly report, so the member may change who gets it
#: (PO-21 to PO-24). Priya wrote the board pack, so the route refuses the member (PO-25).
REPORT_WEEKLY = "Weekly delivery"
REPORT_BOARD = "Board pack"

#: WS-64 OP-6e (D-OP-13). Two agent runs wait for the member (PO-26, PO-27). An agent asks to
#: archive #12, and an agent asks a question on #7. The member answers on the task card only.
AGENT_ARCHIVE = 12
AGENT_QUESTION = 7
AGENT_NAME = "Claude Code"

#: WS-64 OP-10 (D-OP-16). A folder in the space, and the projects inside it (PO-28).
FOLDER = "Clients"
FOLDER_PROJECTS = ("Acme rollout", "Globex pilot")

#: WS-SF SF-5b (software_factory.md §3.5). The known bug, and the report of it that the
#: member pastes (PO-29). The stub stores the verdict "duplicate of #9" for each capture.
KNOWN_BUG = 9
BUG_REPORT = "The badge printer jams on every second badge"
BUG_REASON = "The same badge printer fault as the known bug."

#: WS-39 EM-5 (project_management_app.md §13.10.7). The open milestones of Launch, as
#: ``(name, state word, state code, line)``. The words are the ones of EM-6.
MILESTONE_AT_RISK = "Samples reach the customers"
MILESTONE_CALM = "Press kit is out"
AT_RISK_LINE = "Ship the samples is due after the milestone date."
#: The three tasks of Launch that the member puts in one milestone (PO-33).
EVENT_TASKS = (4, 6, 11)

MEMBER = Member("asha.iyer@eval.example", "Asha Iyer")
#: A second member. PO-3's email comes from her.
PRIYA = Member("priya.menon@eval.example", "Priya Menon")


def _lanes(project: str, *rows: tuple[str, str]) -> tuple[Lane, ...]:
    return tuple(Lane(ident("lane", project, name), name, category) for name, category in rows)


def load(today: date | None = None) -> Dataset:
    """The dataset for *today* (default: the member's date now, in
    :data:`TIMEZONE`)."""
    day = today or datetime.now(ZoneInfo(TIMEZONE)).date()

    def due(offset: int | None) -> date | None:
        return None if offset is None else day + timedelta(days=offset)

    launch = Project(ident("project", "Launch"), "Launch", _lanes(
        "Launch", ("To do", "todo"), ("In progress", "in_progress"),
        ("In review", "in_progress"), ("Done", "done"),
    ), types=(
        TaskType(ident("type", "Launch", "Bug"), "Bug"),
        TaskType(ident("type", "Launch", "Chore"), "Chore"),
    ), fields=(
        Field(ident("field", "Launch", "customer"), "customer", "Customer", "select",
              ("Acme", "Globex")),
    ))
    ops = Project(ident("project", "Ops"), "Ops", _lanes(
        "Ops", ("Backlog", "todo"), ("Doing", "in_progress"), ("Done", "done"),
    ))
    me, priya = MEMBER.email, PRIYA.email
    rows = (
        (1, "Draft the launch plan", "Launch", "Done", -10, (me,)),
        (2, "Book the venue", "Launch", "To do", -3, (priya,)),
        (3, "Write the press note", "Launch", "In progress", -1, (me,)),
        (4, "Order the banners", "Launch", "To do", 5, (priya,)),
        (5, "Send the invites", "Launch", "In review", -7, (me,)),
        (6, "Plan the demo", "Launch", "To do", None, ()),
        (7, "Clean the demo printer", "Ops", "Doing", 2, (me,)),
        (8, "Renew the domain", "Ops", "Backlog", -2, (me,)),
        (9, "Fix the badge printer", "Ops", "Done", -4, (priya,)),
        (10, "Check the stock", "Ops", "Backlog", 0, ()),
        (11, "Pack the kits", "Launch", "To do", 1, (priya,)),
        (12, "Ship the samples", "Launch", "In progress", 3, (me,)),
    )
    tasks = tuple(Task(n, title, p, lane, due(off), who) for n, title, p, lane, off, who in rows)
    return Dataset(
        today=day, organization_id=ORGANIZATION_ID, space_id=ident("space", "Product"),
        space="Product", members=(MEMBER, PRIYA), projects=(launch, ops), tasks=tasks,
        timezone=TIMEZONE,
    )


# ── the expected values, from the dataset alone ─────────────────────────────


def overdue(ds: Dataset) -> list[Task]:
    """Every overdue task the member can see, by number."""
    return sorted((t for t in ds.tasks if ds.is_overdue(t)), key=lambda t: t.number)


def next_monday(today: date) -> date:
    """The Monday of next week. On a Monday it is seven days ahead."""
    return today + timedelta(days=7 - today.weekday())


def weekday_name(day: date) -> str:
    return WEEKDAYS[day.isoweekday() - 1]
