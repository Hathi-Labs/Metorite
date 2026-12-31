"""Park and ask: the approval gate of a run with no person present (WS-AUTO AUTO-7b).

Spec: ``project-docs/specs/proactive_agent.md`` §4.2. Decisions: D161, D131
rule 4.

A run of ``service.UNATTENDED_TRIGGERS`` carries the mark of
``acb_common.no_person`` (AUTO-7a). So the run cannot approve its own gate.
AUTO-7a filed a broker proposal that any approver could settle. With
``AUTO_PARK_ORGS`` on, the gate asks ONE person instead: the owner of the
workflow, ``workflows.owner_email``, read in the org of the run.

**One transaction.** ``service._hold_at_gate`` opens one ``_run_session(org)``
and calls :func:`park_with_decision`. That call makes the subject task, asks
the decision and writes the pause row. A failure rolls all three back, and
the gate takes the broker door of AUTO-7a. The gate never files both.

**The subject.** A private task in the owner's personal project, one for each
parked gate. ``create_personal_task(..., announce=False)`` makes it, so no
``pm.task.created`` event starts a workflow. Without that, a workflow with an
event trigger on that event could park and start itself again with no end.

**The question.** :func:`park_question` builds it from the stored workflow
name and the node label only. A trigger payload or a node output never
reaches it.

**Who answers.** Only the decider, through the answer route of
``routes/projects/decisions.py``. That route refuses a run with no person
present before any read. This module never writes ``answered_by``,
``answer_key`` or ``answered_at``, and never calls ``answer_decision``.

**The settle.** ``scheduler.scan_decided_pauses`` reads the decision ROW in the
org of the run. :func:`outcome_of` names the outcome from that row only:
``yes`` from the decider resumes, any other answer ends the run, and the DB
clock ends an unanswered one. The snapshot, the trigger payload and a node
output never decide. :func:`end_parked` ends a run with a compare-and-set on
the pause row. Only the winner tells the member, once.

**The write (STU-B2c-2d).** A ``studio_write`` node directly after the gate
runs only when :func:`approved_write_digest` reads the same decision row
again, in the run's org, and finds a yes of the owner. The question of such a
gate names the write (:func:`park_write_question`), and the decision payload
binds its digest. The door refuses a write whose digest differs. The decision is the ONE
approval of that write, and the Studio door opens no second card.

**The record (WFC-4a-2b-2).** The question of an update names the record
by its title, which ``plan_workflow_write`` reads as the owner, on the run's
session, at the park. A record that the owner cannot read then refuses the
park with :data:`RECORD_GONE`, and the gate fails the run with no card. The
title never enters the digest.

**The write of a record change (BRAIN-5b).** ``record_write.hold`` passes
``record_write=True`` for a run that a record change started. The card then
shows each value (``record_write.card_detail``), and the payload also binds the
version of the app under :data:`APP_VERSION`. The rules are in
``routes/workflows/record_write.py``.

**The post (CH-TEAM-2b).** A ``channel_post`` node directly after the gate
parks on every run, attended or not, when ``TEAM_CHANNELS_ORGS`` opens the
org (``routes/workflows/channel_post.py``). The caller passes a
:class:`PostPark`. Its question names the channel and the text, and the
decision payload binds :data:`POST_DIGEST`. The step reads it again with
:func:`approved_post_digest` before the send.

**The report (CH-TEAM-2c).** :func:`file_owner_report` makes one private
task for the owner on the same seam, with ``announce=False``: the report of a
post at Act and report, and the report of a level that went back to Ask each
run.

**No score for any person (ALN-Q5).** Nothing here counts, groups or ranks a
person.

The flag ``AUTO_PARK_ORGS`` (default empty) has one reader,
:func:`park_allowed`. ``DECISIONS_ORGS`` must list the org too.

Fence: ``tests/unit/test_auto_park.py`` (R8).
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any

from acb_common import get_logger, get_settings
from acb_common.db import session_actor
from sqlalchemy import text

_log = get_logger("gateway.workflows.park")

#: The two options of a parked gate. The keys are the only answer vocabulary.
YES, NO = "yes", "no"
OPTIONS: tuple[dict[str, str], ...] = (
    {"key": YES, "label": "Yes, let the run go on"},
    {"key": NO, "label": "No, stop the run"},
)
#: How long a parked gate waits for its answer. It is inside the bounds of
#: ``decisions.MIN_LIFE`` and ``decisions.MAX_LIFE``.
PARK_LIFE = timedelta(days=7)
#: The longest question. ``decisions.QUESTION_MAX`` and the CHECK hold it too.
QUESTION_MAX = 140
_NAME_MAX = 60
_LABEL_MAX = 48

#: What :func:`outcome_of` can name.
WAIT, RESUME, DECLINE, EXPIRE = "wait", "resume", "decline", "expire"
#: What :func:`settled_outcome` adds: the owner deleted the card (BRAIN-5b).
GONE = "gone"
#: The error of a run that a parked gate ended.
DECLINED = "decision declined"
EXPIRED = "decision expired"
CARD_DELETED = ("The approval card was deleted, so nobody can answer it. "
                "This step wrote nothing (card_deleted).")
#: The error of a run that :func:`end_parked` ends, by its outcome.
END_WORDS = {DECLINE: DECLINED, EXPIRE: EXPIRED, GONE: CARD_DELETED}

#: The description of the subject task.
SUBJECT_TEXT = (
    "A workflow run stopped at an approval step, and it waits for your answer. "
    "Answer Yes to let it go on, or No to stop it. If nobody answers in 7 days, "
    "the run stops."
)
#: The comment that tells the member that the question expired.
EXPIRED_TEXT = "Nobody answered this question in time, so the workflow run stopped."


@dataclass(frozen=True)
class PostPark:
    """The card of a gate that clears a channel post (CH-TEAM-2b). The step
    module builds it from the pinned graph and the channel row."""

    question: str
    description: str
    digest: str
    #: The exact text of a computed post (CH-TEAM-3b), or None for a literal
    #: text. The payload binds it under :data:`POST_TEXT`, and an approval
    #: sends this text and no other.
    text: str | None = None
    #: The org's local date of a computed post, as ``YYYY-MM-DD``, or None.
    #: The payload binds it under :data:`POST_DAY`. An approval on another
    #: day sends nothing (``channel_post.DIGEST_STALE``).
    day: str | None = None


class ParkRefused(Exception):
    """A fact that the park needs is missing. The gate takes the broker door."""

    def __init__(self, reason: str, field: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        #: BRAIN-5b. The key of the field that the refusal names, never a value.
        self.field = field


class ParkLost(Exception):
    """The run moved under the end of a parked gate. The caller rolls back."""


# ── The flag ────────────────────────────────────────────────────────────────


def park_allowed(organization_id: str | None) -> bool:
    """True when ``AUTO_PARK_ORGS`` lists the org, or holds ``*``, AND
    ``DECISIONS_ORGS`` lists it too. Default OFF.

    The org is the stored org of the run, never request input (R5). It reads
    ``get_settings()`` on each call, so a flag reload applies a change.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "auto_park_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    if "*" not in listed and org not in listed:
        return False
    from gateway.routes.projects.decisions import decisions_allowed

    return decisions_allowed(org)


# ── The ask ─────────────────────────────────────────────────────────────────


def _clip(value: str, limit: int) -> str:
    clean = " ".join(str(value or "").split())
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def park_question(workflow_name: str, node_label: str) -> str:
    """The question of a parked gate, from two STORED fields only."""
    name = _clip(workflow_name, _NAME_MAX) or "a workflow"
    label = _clip(node_label, _LABEL_MAX) or "its approval step"
    return f'Let the workflow "{name}" go past "{label}"?'[:QUESTION_MAX]


def asker(workflow_id: str) -> str:
    """The actor of the ask and of the tell, ``system:workflow:<id>``."""
    from gateway.routes.projects.automation import workflow_actor

    return workflow_actor(workflow_id)


#: Why a park refused a gate whose Studio write does not resolve. The gate
#: then fails the run and files no broker card (fix round 2).
WRITE_UNRESOLVED = "write_unresolved"
#: Why a park refused a gate whose update names a record that the owner
#: cannot read now (WFC-4a-2b-2). The gate fails the run as for
#: :data:`WRITE_UNRESOLVED`. The write of a run uses the same code when the
#: record goes after the park.
RECORD_GONE = "record_gone"
#: The key of the write digest in the decision payload (fix round 1).
WRITE_DIGEST = "write_digest"
#: The key of the published version of the target app in the decision payload
#: (BRAIN-5b). Only the card of a record change binds it.
APP_VERSION = "app_version"
#: The key of the post digest in the decision payload (CH-TEAM-2b).
POST_DIGEST = "post_digest"
#: The key of the exact text of a computed post in the decision payload
#: (CH-TEAM-3b). The payload stays server-side, so only the park writes it.
POST_TEXT = "post_text"
#: The key of the org's local date of a computed post in the decision
#: payload (CH-TEAM-3b). The text is true only for that day.
POST_DAY = "post_day"
_PACKAGE_MAX = 32
_OBJECT_MAX = 24
_VALUE_MAX = 40
_KEY_MAX = 40
#: The most characters of a record title in the description (WFC-4a-2b-2).
#: The question clips it at :data:`_VALUE_MAX`.
_TITLE_DETAIL_MAX = 80
#: What the card shows for a title whose key holds a secret word.
HIDDEN = "(hidden)"
#: The most characters of the description of a write gate. Fix round 2: the
#: text is never cut in silence. A field past the bound keeps its key, and a
#: key past the bound is counted in a line that says so.
_DETAIL_MAX = 1500
#: A field whose key holds one of these words shows no value in the question.
_SECRET_WORDS = ("token", "secret", "password", "credential", "api_key", "apikey", "key",
                 "access_key", "private_key", "pin", "auth")


def secret_key(key: Any) -> bool:
    """True when the field key *key* holds a word of :data:`_SECRET_WORDS`.
    Then the card shows no value of that field (and no title of that key)."""
    low = str(key or "").lower()
    return any(w in low for w in _SECRET_WORDS)


def _title_of(plan: Any, limit: int) -> str | None:
    """The record title that a plan names, clipped to *limit*, or
    :data:`HIDDEN` when the title key holds a secret word (WFC-4a-2b-2).
    None when the plan names no title: a create, or an old plan."""
    if getattr(plan, "title_hidden", False):
        return HIDDEN
    title = _clip(getattr(plan, "title", None) or "", limit)
    return title or None


def park_write_question(workflow_name: str, plan: Any) -> str:
    """The question of a gate that clears a Studio write (fix round 1). It
    names the verb, the object and the package, so the owner approves the
    write that runs. Stored fields and the package read only.

    WFC-4a-2b-2: an update names its record by the title that the plan read
    as the owner at the park. A hidden title shows :data:`HIDDEN`. The title
    gets the room that the other parts leave, up to :data:`_VALUE_MAX`, so
    the whole question fits :data:`QUESTION_MAX` and ends with "?"."""
    from gateway.routes.studio.invoke import WORKFLOW_VERBS

    name = _clip(workflow_name, 32) or "a workflow"
    verb = WORKFLOW_VERBS.get(plan.op, plan.op)
    obj = _clip(plan.object, _OBJECT_MAX)
    package = _clip(plan.package_name, _PACKAGE_MAX) or "a Studio app"
    frame = f'Let "{name}" {verb} "" in {obj} of "{package}"?'
    title = _title_of(plan, max(1, min(_VALUE_MAX, QUESTION_MAX - len(frame))))
    if title is not None:
        shown = title if title == HIDDEN else f'"{title}"'
        return f'Let "{name}" {verb} {shown} in {obj} of "{package}"?'[:QUESTION_MAX]
    return f'Let "{name}" {verb} a record of {obj} in "{package}"?'[:QUESTION_MAX]


def _shown(key: str, value: Any) -> str:
    """One field line. ``_clip`` ends a cut value with an ellipsis."""
    if secret_key(key):
        return f"- {key}: {HIDDEN}"
    return f"- {key}: {_clip(json.dumps(value, default=str), _VALUE_MAX)}"


def _field_lines(data: dict[str, Any], budget: int) -> list[str]:
    """The field lines of a write, within *budget* characters, never cut in
    silence (fix round 2). Each field gets a line with its value while the
    lines fit. The rest keep their key names on one line. Keys that do not
    fit there either are counted: "N more fields not shown".

    The value lines leave room for the key names of every field, up to half
    of the budget, so a long value cannot push the keys out."""
    keys = [_clip(str(k), _KEY_MAX) for k in data]
    # The width of the key list. ALN-Q5: this module adds up no person, so
    # the fence of test_auto_park bars ``sum(`` here, and a loop adds up text.
    width = 0
    for k in keys:
        width += len(k) + 2
    keys_room = min(width, budget // 2)
    lines: list[str] = []
    used = 0
    for i, (key, value) in enumerate(zip(keys, data.values(), strict=True)):
        line = _shown(key, value)
        if used + len(line) + 1 <= budget - keys_room - 40:
            lines.append(line)
            used += len(line) + 1
            continue
        rest = keys[i:]
        named: list[str] = []
        room = budget - used - len("Values not shown for: ") - 40
        taken = 0
        for k in rest:
            if taken + len(k) + 2 > room:
                break
            named.append(k)
            taken += len(k) + 2
        if named:
            lines.append("Values not shown for: " + ", ".join(named))
        if len(rest) > len(named):
            lines.append(f"{len(rest) - len(named)} more fields not shown.")
        return lines
    return lines


def park_write_detail(plan: Any, record_id: Any, data: Any) -> str:
    """The description of the subject task of a write gate: the action, the
    record and each field. A field whose key looks like a secret shows no
    value. The text stays within :data:`_DETAIL_MAX`, and it never drops a
    field in silence (fix round 2)."""
    lines = [SUBJECT_TEXT, "", f"The write: {plan.uses} in the app \"{plan.package_name}\"."]
    title = _title_of(plan, _TITLE_DETAIL_MAX)
    if record_id and title is not None:
        lines.append(f"Record: {title} ({record_id})")
    elif record_id:
        lines.append(f"Record: {record_id}")
    if isinstance(data, dict) and data:
        lines.append(f"Fields ({len(data)}):")
        head = len("\n".join(lines)) + 1
        lines.extend(_field_lines(data, _DETAIL_MAX - head))
    return "\n".join(lines)


def _write_below(serialized: Any, node_id: str) -> dict[str, Any] | None:
    """The ``studio_write`` block that the gate *node_id* clears, or None."""
    from gateway.routes.workflows.engine.graph import runtime_gate_of

    if not isinstance(serialized, dict):
        return None
    for block in serialized.get("blocks") or []:
        if str(block.get("type") or "") == "studio_write" and runtime_gate_of(
                serialized, str(block.get("id"))) == node_id:
            return block
    return None


_INSERT_PAUSE = (
    "INSERT INTO workflow_run_pauses (id, run_id, node_id, snapshot, reason, status) "
    "VALUES (CAST(:id AS uuid), :run_id, :node_id, :snapshot ::jsonb, 'approval', "
    "'pending')"
)


async def _insert_pause(
    db: Any, *, pause_id: str, run_id: str, node_id: str, snapshot: dict[str, Any],
) -> None:
    await db.execute(
        text(_INSERT_PAUSE),
        {
            "id": pause_id,
            "run_id": run_id,
            "node_id": node_id,
            "snapshot": json.dumps(snapshot, default=str),
        },
    )


async def _owner_in_org(db: Any, who: str, org: str) -> bool:
    """True when *who* is an ACTIVE member of *org*.

    ``core.resolve_organization_id`` is the one directory seam, and it answers
    None for a member who is not active. A member of another org resolves to
    that org, so the compare refuses them.
    """
    from gateway.routes.projects.core import resolve_organization_id

    member_org = await resolve_organization_id(db, who)
    return bool(member_org) and str(member_org).strip().lower() == org


async def park_with_decision(
    db: Any,
    *,
    organization_id: str,
    owner: str,
    workflow_id: str,
    workflow_name: str,
    run_id: str,
    node_id: str,
    node_label: str,
    snapshot: dict[str, Any],
    post: PostPark | None = None,
    record_write: bool = False,
    values: Any = None,
) -> dict[str, str]:
    """Make the subject task, ask the owner and write the pause, on *db*.

    *db* is the caller's ``_run_session(org)``, and the caller binds the org
    for :func:`decisions.ask_decision`. Nothing here commits. Raises
    :class:`ParkRefused` or :class:`decisions.DecisionRefused` when a fact is
    missing, and the caller's rollback then removes each row.

    *post* (CH-TEAM-2b) is the card of a gate that clears a channel post. Its
    question and description replace the plain ones, and the payload binds
    its digest under :data:`POST_DIGEST`. A computed post (CH-TEAM-3b) also
    binds its exact text under :data:`POST_TEXT`, and its day under
    :data:`POST_DAY`.

    *record_write* (BRAIN-5b) is True for the write of a record change. The
    description then shows each value, and the payload binds
    :data:`APP_VERSION`. BRAIN-5d: the step may take values of that record.
    *values* (``record_values.RecordValues``) reads them here, and only the
    description holds one. BRAIN-5g: the caller prepared it before *db*. A gate
    with no write below it, or an app with no version, then refuses the park.
    """
    from gateway.routes.projects.core import load_default_status
    from gateway.routes.projects.decisions import ask_decision
    from gateway.routes.projects.personal import (
        create_personal_task,
        ensure_personal_project,
    )

    org = str(organization_id or "").strip().lower()
    who = str(owner or "").strip().lower()
    if not org or "@" not in who:
        raise ParkRefused("no_owner")
    # The owner must be an ACTIVE member of THIS org, before any write. The
    # ask holds a second wall: a decider who cannot open the task is refused.
    if not await _owner_in_org(db, who, org):
        raise ParkRefused("owner_not_member")

    question, description, write_digest = park_question(workflow_name, node_label), \
        SUBJECT_TEXT, None
    app_version: int | None = None
    block = None if post is not None else _write_below(snapshot.get("serialized"), node_id)
    if post is not None:
        question, description = post.question[:QUESTION_MAX], post.description
    if block is not None:
        # STU-B2c-2d fix round 1: the gate clears a Studio write, so the
        # question names it, and the decision binds its digest.
        from gateway.routes.studio.invoke import WorkflowPlanRefused, plan_workflow_write

        config = block.get("config") if isinstance(block.get("config"), dict) else {}
        try:
            plan = await plan_workflow_write(
                db, member=who, package_id=config.get("package_id"),
                action=config.get("action"), data=config.get("data"),
                record_id=config.get("record_id"), resolve=values)
        except WorkflowPlanRefused as refused:
            # WFC-4a-2b-2 fix round: a delete, or a verb and a record id
            # that disagree. The gate fails the run with its own words.
            raise ParkRefused(refused.reason) from refused
        if plan is None:
            raise ParkRefused(WRITE_UNRESOLVED)
        if plan.record_gone:
            # WFC-4a-2b-2: the owner cannot read the record of the update
            # now. A card could only end in a failed write.
            raise ParkRefused(RECORD_GONE)
        question = park_write_question(workflow_name, plan)
        # F10b-2a: the card shows the data that the digest binds, with the
        # declared set of the action merged in.
        description = park_write_detail(plan, config.get("record_id"), plan.data)
        write_digest = plan.digest
        if record_write and plan.version is not None:
            from gateway.routes.workflows.record_write import card_detail, shown, title_or_none

            # A record with no title has its id as the title, and no card shows an id.
            title = title_or_none(plan.title)
            plan = replace(plan, title=title)
            question = park_write_question(shown(workflow_name), replace(
                plan, title=shown(title) if title else title,
                package_name=shown(plan.package_name)))
            description = await card_detail(
                db, member=who, workflow_name=workflow_name,
                package_id=str(config.get("package_id")), plan=plan,
                record_id=config.get("record_id"), values=values and values.found)
            app_version = int(plan.version)
    if record_write and app_version is None:
        raise ParkRefused(WRITE_UNRESOLVED)
    async with session_actor(db, asker(workflow_id)):
        project = await ensure_personal_project(db, who)
        project_id = str(project.id)
        status = await load_default_status(db, project_id)
        task = await create_personal_task(
            db, who, project_id, project_id, str(status.id),
            {"title": question, "description": description, "source": "automation"},
            announce=False,
        )
    task_id = str(task.id)
    pause_id = str(uuid.uuid4())
    decision = await ask_decision(
        db,
        task_id=task_id,
        decider=who,
        question=question,
        options=[dict(o) for o in OPTIONS],
        asked_by=asker(workflow_id),
        source="auto",
        payload={
            "run_id": run_id,
            "pause_id": pause_id,
            "node_id": node_id,
            "workflow_id": workflow_id,
            **({WRITE_DIGEST: write_digest} if write_digest else {}),
            **({APP_VERSION: app_version} if app_version is not None else {}),
            **({POST_DIGEST: post.digest} if post is not None else {}),
            **({POST_TEXT: post.text} if post is not None and post.text else {}),
            **({POST_DAY: post.day} if post is not None and post.day else {}),
        },
        expires_in=PARK_LIFE,
    )
    await _insert_pause(
        db,
        pause_id=pause_id,
        run_id=run_id,
        node_id=node_id,
        snapshot={
            **snapshot,
            "decision_id": decision["id"],
            "subject_task_id": task_id,
            "decider": who,
        },
    )
    return {"decision_id": decision["id"], "task_id": task_id, "pause_id": pause_id}


# ── The settle ──────────────────────────────────────────────────────────────

#: The parked gates of one org that wait on a decision. The org is bound by
#: the session, and the outer predicate names it again.
PARKED_SQL = (
    "SELECT p.id, p.run_id, p.snapshot, r.organization_id, r.workflow_id, "
    "       r.workflow_name "
    "  FROM workflow_run_pauses p "
    "  JOIN workflow_runs r ON r.id = p.run_id "
    " WHERE p.reason = 'approval' AND p.status = 'pending' "
    "   AND r.status = 'paused' "
    "   AND p.snapshot ->> 'decision_id' IS NOT NULL "
    "   AND r.organization_id = CAST(:org AS uuid)"
)

#: One decision of a parked gate. It must be an ``auto`` decision asked for
#: THIS run and THIS pause, so an answer to gate 1 never opens gate 2. The
#: expiry is read with the DB clock.
_DECISION_SQL = (
    "SELECT id, decider, answered_by, answer_key, answered_at, subject_id, payload, "
    "       (expires_at <= now()) AS is_expired "
    "  FROM pm_decisions "
    " WHERE id = CAST(:id AS uuid) AND source = 'auto' "
    "   AND payload ->> 'run_id' = :run_id "
    "   AND payload ->> 'pause_id' = :pause_id"
)


def decision_id_of(snapshot: Any) -> str | None:
    """The decision id that a parked gate's snapshot holds, or None."""
    if not isinstance(snapshot, dict):
        return None
    raw = snapshot.get("decision_id")
    if not raw:
        return None
    try:
        return str(uuid.UUID(str(raw)))
    except (TypeError, ValueError):
        return None


async def read_decision(
    db: Any, decision_id: str, run_id: str, pause_id: str,
) -> Any | None:
    """The decision row of one parked gate, in the org that *db* binds, or
    None. *run_id* and *pause_id* come from the pause row that the scan read."""
    return (
        await db.execute(
            text(_DECISION_SQL),
            {"id": decision_id, "run_id": str(run_id), "pause_id": str(pause_id)},
        )
    ).fetchone()


def outcome_of(decision: Any | None) -> str:
    """What the stored decision row says. Nothing else decides.

    ``resume`` only for the key ``yes`` from the decider. Any other answer is
    ``decline``. An unanswered row is ``expire`` once the DB clock passed its
    ``expires_at``, and ``wait`` before that. A missing row is ``wait``: the
    run stays parked, and nothing resumes it.
    """
    if decision is None:
        return WAIT
    if decision.answered_at is not None:
        who = str(decision.answered_by or "").strip().lower()
        decider = str(decision.decider or "").strip().lower()
        if decision.answer_key == YES and who and who == decider:
            return RESUME
        return DECLINE
    return EXPIRE if decision.is_expired else WAIT


async def settled_outcome(db: Any, decision: Any | None) -> str:
    """:func:`outcome_of`, and :data:`GONE` for an open card of a record change
    (BRAIN-5b) whose task is deleted: nobody can answer it. Each other card
    waits for its expiry, as before."""
    outcome = outcome_of(decision)
    if outcome != WAIT or decision is None:
        return outcome
    payload = decision.payload
    if isinstance(payload, str):
        payload = json.loads(payload)
    if not isinstance(payload, dict) or payload.get(APP_VERSION) is None:
        return outcome
    alive = (await db.execute(text("SELECT 1 FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
                              {"t": str(decision.subject_id)})).fetchone()
    return outcome if alive is not None else GONE


async def approved_write_digest(
    db: Any,
    *,
    organization_id: str,
    owner: str,
    decision_id: str,
    run_id: str,
    pause_id: str,
) -> str | None:
    """The write digest that the parked decision approved, or None
    (STU-B2c-2d). *db* binds the run's org.

    The ``studio_write`` node reads the decision ROW again, in the org of the
    run, as the scan read it. It gets a digest only when :func:`outcome_of`
    gives :data:`RESUME`, the decider is *owner* (``workflows.owner_email``,
    read in the same org), :func:`_owner_in_org` finds the owner ACTIVE in
    that org now, and the payload holds the ``write_digest`` of the park. The
    snapshot, the trigger payload and a node output never decide. The door
    then writes only when the write it would run has the same digest.
    """
    return await _approved_value(
        db, WRITE_DIGEST, organization_id=organization_id, owner=owner,
        decision_id=decision_id, run_id=run_id, pause_id=pause_id)


async def approved_app_version(
    db: Any,
    *,
    organization_id: str,
    owner: str,
    decision_id: str,
    run_id: str,
    pause_id: str,
) -> int | None:
    """The version of the target app that the parked decision approved, or None
    (BRAIN-5b). The same rule as :func:`approved_write_digest`, for the payload
    key :data:`APP_VERSION`. The door writes only while the app runs it."""
    found = await _approved_value(
        db, APP_VERSION, organization_id=organization_id, owner=owner,
        decision_id=decision_id, run_id=run_id, pause_id=pause_id)
    return int(found) if found is not None and found.isdecimal() else None


async def approved_post_digest(
    db: Any,
    *,
    organization_id: str,
    owner: str,
    decision_id: str,
    run_id: str,
    pause_id: str,
) -> str | None:
    """The post digest that the parked decision approved, or None
    (CH-TEAM-2b). The same rule as :func:`approved_write_digest`, for the
    payload key :data:`POST_DIGEST`. The step sends only when the post that
    it would send has the same digest."""
    return await _approved_value(
        db, POST_DIGEST, organization_id=organization_id, owner=owner,
        decision_id=decision_id, run_id=run_id, pause_id=pause_id)


async def approved_post_text(
    db: Any,
    *,
    organization_id: str,
    owner: str,
    decision_id: str,
    run_id: str,
    pause_id: str,
) -> str | None:
    """The exact text of a computed post that the parked decision approved,
    or None (CH-TEAM-3b). The same rule as :func:`approved_post_digest`, for
    the payload key :data:`POST_TEXT`. The step sends this text, and it never
    computes the text again between the park and the send."""
    return await _approved_value(
        db, POST_TEXT, organization_id=organization_id, owner=owner,
        decision_id=decision_id, run_id=run_id, pause_id=pause_id)


async def approved_post_day(
    db: Any,
    *,
    organization_id: str,
    owner: str,
    decision_id: str,
    run_id: str,
    pause_id: str,
) -> str | None:
    """The org's local date of a computed post that the parked decision
    approved, or None (CH-TEAM-3b). The same rule as
    :func:`approved_post_text`, for the payload key :data:`POST_DAY`."""
    return await _approved_value(
        db, POST_DAY, organization_id=organization_id, owner=owner,
        decision_id=decision_id, run_id=run_id, pause_id=pause_id)


#: The post decisions of one gate that break a row of approved runs
#: (CH-TEAM-2d-2). The window starts at the oldest decision of the row. A
#: decision outside the row breaks it when an answer other than the
#: decider's ``yes`` came, or when it expired with no answer. The org is
#: bound by the session, and the predicate names it again.
_STREAK_BREAK_SQL = (
    "WITH approved AS ("
    "  SELECT id, created_at FROM pm_decisions "
    "   WHERE organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid "
    "     AND id = ANY(CAST(:ids AS uuid[])) AND source = 'auto' "
    "     AND payload ->> 'workflow_id' = :wid AND payload ->> 'node_id' = :gate "
    "     AND (payload ->> :key) IS NOT NULL) "
    "SELECT (SELECT array_agg(id::text) FROM approved) AS found, EXISTS ("
    "  SELECT 1 FROM pm_decisions d "
    "   WHERE d.organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid "
    "     AND d.source = 'auto' "
    "     AND d.payload ->> 'workflow_id' = :wid AND d.payload ->> 'node_id' = :gate "
    "     AND (d.payload ->> :key) IS NOT NULL "
    "     AND NOT (d.id = ANY(CAST(:ids AS uuid[]))) "
    "     AND d.created_at >= (SELECT min(created_at) FROM approved) "
    "     AND ((d.answered_at IS NOT NULL "
    "           AND NOT (d.answer_key = :yes "
    "                    AND lower(d.answered_by) = lower(d.decider))) "
    "          OR (d.answered_at IS NULL AND d.expires_at <= now()))"
    ") AS broken"
)


async def post_streak_broken(
    db: Any, *, workflow_id: str, gate: str, decision_ids: tuple[str, ...],
) -> bool:
    """True when a post decision of the gate *gate* breaks the row of
    *decision_ids* (CH-TEAM-2d-2, D131.5). *db* binds the run's org.

    A rejected or expired decision of the same gate, asked on or after the
    oldest decision of the row, breaks it. A decision of the row that does
    not read back breaks it too (fail closed). Only the ledger of the post
    names *decision_ids*, so no request input reaches this read (R5)."""
    ids = [str(uuid.UUID(str(i))) for i in decision_ids]
    if not ids:
        return True
    row = (await db.execute(text(_STREAK_BREAK_SQL), {
        "ids": ids, "wid": str(workflow_id), "gate": str(gate), "key": POST_DIGEST,
        "yes": YES})).first()
    if row is None or {str(f) for f in (row.found or [])} != set(ids):
        return True
    return bool(row.broken)


async def _approved_value(
    db: Any,
    key: str,
    *,
    organization_id: str,
    owner: str,
    decision_id: str,
    run_id: str,
    pause_id: str,
) -> str | None:
    """The payload value *key* of a decision that the owner approved, or
    None. The rule of :func:`approved_write_digest`."""
    org = str(organization_id or "").strip().lower()
    who = str(owner or "").strip().lower()
    if not org or "@" not in who:
        return None
    decision = await read_decision(db, decision_id, run_id, pause_id)
    if outcome_of(decision) != RESUME:
        return None
    if str(decision.decider or "").strip().lower() != who:
        return None
    if not await _owner_in_org(db, who, org):
        return None
    payload = decision.payload
    if isinstance(payload, str):
        payload = json.loads(payload)
    digest = payload.get(key) if isinstance(payload, dict) else None
    return str(digest) if digest else None


async def end_parked(
    db: Any,
    *,
    pause_id: str,
    run_id: str,
    outcome: str,
    workflow_id: str,
    subject_task_id: str | None,
    decision_id: str,
) -> bool:
    """End one parked run: the pause ``rejected``, the run ``cancelled``.

    The pause UPDATE is the compare-and-set. A loser returns False and writes
    nothing. The run UPDATE holds the matching guard, and a loss there raises
    :class:`ParkLost`, so the caller rolls the pause back too. Only the
    winner of an expiry writes the tell, one comment on the subject task.

    ⚠️ **The tell never blocks the end.** The owner can delete the subject
    task before an answer, and then only the expiry can end the run. So the
    tell runs only while the task row exists, inside a SAVEPOINT. A failed
    tell rolls back the savepoint alone, and the end of the run commits.
    """
    if outcome not in END_WORDS:
        raise ValueError(f"end_parked takes {DECLINE}, {EXPIRE} or {GONE}, not {outcome}")
    won = (
        await db.execute(
            text(
                "UPDATE workflow_run_pauses SET status = 'rejected', resolved_at = now() "
                "WHERE id = CAST(:id AS uuid) AND status = 'pending' RETURNING id"
            ),
            {"id": pause_id},
        )
    ).fetchone()
    if won is None:
        return False
    ran = (
        await db.execute(
            text(
                "UPDATE workflow_runs SET status = 'cancelled', error = :error, "
                "finished_at = now() "
                "WHERE id = CAST(:id AS uuid) AND status = 'paused' RETURNING id"
            ),
            {"id": run_id, "error": END_WORDS[outcome]},
        )
    ).fetchone()
    if ran is None:
        raise ParkLost(run_id)
    if outcome == EXPIRE and subject_task_id:
        await _tell_expired(db, workflow_id, subject_task_id, decision_id)
    return True


async def _tell_expired(
    db: Any, workflow_id: str, subject_task_id: str, decision_id: str,
) -> None:
    """One comment on the subject task, in its own SAVEPOINT. It writes
    nothing when the task is gone, and it never raises."""
    from gateway.routes.projects.core import record_activity

    try:
        async with db.begin_nested():
            alive = (
                await db.execute(
                    text("SELECT 1 FROM pm_tasks WHERE id = CAST(:t AS uuid)"),
                    {"t": subject_task_id},
                )
            ).fetchone()
            if alive is None:
                return
            await record_activity(
                db,
                activity_type="comment",
                created_by=asker(workflow_id),
                task_id=subject_task_id,
                body=EXPIRED_TEXT,
                meta={"decision_id": decision_id},
                automation=True,
            )
    except Exception as exc:  # the end of the run commits without the tell
        _log.warning("workflows.parked_tell_failed", error=type(exc).__name__)


async def file_owner_report(db: Any, *, owner: str, title: str, description: str) -> str:
    """One private report task in the owner's personal project, on *db*
    (CH-TEAM-2c, D131.3 and D131.6).

    The report of a post at Act and report, and the report of a level that
    went back to Ask each run. It takes the seam of the park:
    ``create_personal_task(..., announce=False)``, so no ``pm.task.created``
    event starts a workflow that could post and report again with no end.
    Nothing here commits. The caller calls :func:`bump_owner_my_day` after
    its commit. Returns the task id.
    """
    from gateway.routes.projects.core import load_default_status
    from gateway.routes.projects.personal import (
        create_personal_task,
        ensure_personal_project,
    )

    who = str(owner or "").strip().lower()
    if "@" not in who:
        raise ParkRefused("no_owner")
    project = await ensure_personal_project(db, who)
    project_id = str(project.id)
    status = await load_default_status(db, project_id)
    task = await create_personal_task(
        db, who, project_id, project_id, str(status.id),
        {"title": _clip(title, QUESTION_MAX), "description": description,
         "source": "automation"},
        announce=False,
    )
    return str(task.id)


async def bump_owner_my_day(organization_id: str, owner: str) -> None:
    """Move the owner's My Day version after a park commits.

    ``announce=False`` sends no ``pm.*`` event, so the event sink moves no
    version. This calls ``shell.cache.bump_member_safe``, the helper for a
    write of another app after its commit. It waits a bounded time, does
    nothing while ``MY_DAY_CACHE`` is off, and never raises."""
    from gateway.routes.shell import cache as feed_cache

    await feed_cache.bump_member_safe(organization_id, owner)
