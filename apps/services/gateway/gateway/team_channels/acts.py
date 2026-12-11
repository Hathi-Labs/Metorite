"""The park of a write that a tag asks for (FO-43c-2a, task 6099).

Spec: ``project-docs/specs/whatsapp_assistant_channel.md`` §19.3 FO-43c-2
(Q-A to Q-H, the decision shape), and ``front_office_apps.md`` §2.7 rule 3a.
Migration 725 (``team_channel_acts`` and the decision source ``channel``).

A member tags the bot in a team channel and asks for a task. Nothing is
written before the member confirms. :func:`park_act` parks the write as a
My Day decision of the asker, in ONE transaction of the caller, in this
order:

1. ``personal.ensure_personal_project`` for the asker (Q-A).
2. ``personal.create_personal_task(..., announce=False)``: the private
   subject task of the card. It shows the planned title and description
   (Q-G). It is the card vehicle and not the act, so it sends no
   ``pm.task.created`` event and starts no workflow.
3. ``decisions.ask_decision``: source ``channel``, asked by
   ``system:team-channel:<channel_id>``, the asker decides, YES or NO, for
   7 days. The payload holds ``act_id``, ``channel_id`` and
   ``write_digest`` (Q-C).
4. The ``team_channel_acts`` row in ``parked``, with no task id (Q-D).

The settle (FO-43c-2b) reads the decision row, recomputes the digest with
:func:`act_digest` from the act columns, and makes the task as the asker.
This module makes no task of the act.

Rules that must stay true:

* It is the ONE writer of ``team_channel_acts``, and the one caller in the
  package of ``create_personal_task(announce=False)``
  (``test_team_channel_structure.py``).
* It runs in the caller's tenant session, and it opens no connection. It
  takes the org and the asker from the run, never from a model. The tenant
  of the context (``current_tenant``, a ContextVar) and the bound org of the
  session must both be the org of the run (R5). Each check runs before the
  first write.
* With ``TEAM_CHANNELS_ORGS`` or ``DECISIONS_ORGS`` off for the org, it
  writes nothing.
* It reads the read rule again (``read_scope.channel_read_scope``), so a
  policy that lost the action, a paused channel or an asker who left the
  org parks nothing.
* It never calls ``resolve_session_access`` (D-CHT-2), ``create_task_in``
  or the Action Broker.

Fences: ``tests/unit/test_team_channel_write_as_asker_r8.py`` (R8 and
hermetic) and ``tests/unit/test_team_channel_structure.py``.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import text

from gateway.team_channels.flags import team_channels_allowed
from gateway.team_channels.policy import CREATE_TASK
from gateway.team_channels.store import _BOUND_ORG, _channel_uuid

#: The question of the card. It names no title (140 characters at most).
QUESTION = "Make this task in your personal project?"

#: The options of the card. The keys are the keys of ``park.OPTIONS``.
YES, NO = "yes", "no"
OPTIONS: tuple[dict[str, str], ...] = (
    {"key": YES, "label": "Yes, make the task"},
    {"key": NO, "label": "No, do not make it"},
)

#: How long the card waits for the asker.
ACT_LIFE = timedelta(days=7)

#: The states of an act (the CHECK of migration 725).
PARKED, RUNNING, DONE, REFUSED, EXPIRED = "parked", "running", "done", "refused", "expired"
STATES: tuple[str, ...] = (PARKED, RUNNING, DONE, REFUSED, EXPIRED)

#: The payload keys of the decision.
ACT_ID, CHANNEL_ID, WRITE_DIGEST = "act_id", "channel_id", "write_digest"

#: The bounds of the planned task (the CHECKs of migration 725).
TITLE_MAX = 300
DESCRIPTION_MAX = 4000

#: The first lines of the description of the subject task.
SUBJECT_TEXT = (
    "You asked the bot in a team channel to make a task for you. "
    "Answer Yes to make this task in your personal project, or No to drop it. "
    "If nobody answers in 7 days, no task is made."
)

#: Why a park wrote nothing.
NO_ASKER = "no_asker"
WRONG_ORG = "wrong_org"
BAD_TASK = "bad_task"
NOT_ALLOWED = "action_not_allowed"
NO_PROJECTS = "no_projects"

_BOUND_ORG_SQL = f"SELECT {_BOUND_ORG}::text AS org"

_INSERT_SQL = f"""
INSERT INTO team_channel_acts
       (organization_id, id, channel_id, asker, decision_id, write_digest,
        project_id, title, description, state)
VALUES ({_BOUND_ORG}, CAST(:id AS uuid), CAST(:cid AS uuid), :asker,
        CAST(:did AS uuid), :digest, CAST(:pid AS uuid), :title, :description,
        '{PARKED}')
RETURNING id::text AS id
"""

_ACT_COLUMNS = """
id::text AS id, channel_id::text AS channel_id, asker,
decision_id::text AS decision_id, write_digest, project_id::text AS project_id,
title, description, state, task_id::text AS task_id, created_at, updated_at,
settled_at
"""

_READ_SQL = f"""
SELECT {_ACT_COLUMNS}
  FROM team_channel_acts
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:id AS uuid)
"""


class ActRefused(Exception):
    """The park wrote nothing. ``reason`` is one of the codes above."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


@dataclass(frozen=True)
class ParkedAct:
    """What one park made."""

    act_id: str
    decision_id: str
    subject_task_id: str
    project_id: str
    write_digest: str


def asked_by(channel_id: str) -> str:
    """The actor of the ask, ``system:team-channel:<channel_id>``. The
    asker is the decider, and ``ask_decision`` refuses a self decision."""
    return f"system:team-channel:{channel_id}"


def act_digest(*, channel_id: str, asker: str, project_id: str, title: str,
               description: str) -> str:
    """The digest of one planned write (Q-E).

    It binds the channel, the asker, the project id, the title and the
    description only. The settle computes it again from the act columns. A
    changed digest voids the act.
    """
    canon = json.dumps(
        {"channel_id": str(channel_id).lower(), "asker": str(asker).strip().lower(),
         "project_id": str(project_id).lower(), "title": str(title),
         "description": str(description)},
        sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def clean_task(title: Any, description: Any) -> tuple[str, str]:
    """The planned title and description, or :class:`ActRefused`.

    The title is one line of 1 to :data:`TITLE_MAX` characters. The
    description is at most :data:`DESCRIPTION_MAX` characters. Nothing is
    cut, so the digest binds the text that the asker sees.
    """
    if not isinstance(title, str) or (description is not None
                                      and not isinstance(description, str)):
        raise ActRefused(BAD_TASK, "The title and the description are text.")
    line = " ".join(title.split())
    body = (description or "").strip()
    if not line or len(line) > TITLE_MAX:
        raise ActRefused(BAD_TASK, f"A task title is 1 to {TITLE_MAX} characters.")
    if len(body) > DESCRIPTION_MAX:
        raise ActRefused(BAD_TASK, f"A task description is at most {DESCRIPTION_MAX} characters.")
    return line, body


def act_detail(title: str, description: str) -> str:
    """The description of the subject task: what the asker confirms.

    It shows the planned title and description in full, as
    ``park.park_write_detail`` shows the write of a workflow park.
    """
    lines = [SUBJECT_TEXT, "", f"Title: {title}"]
    lines.append(f"Description: {description}" if description else "Description: (none)")
    return "\n".join(lines)


async def park_act(db: Any, run: Any, *, title: Any, description: Any = "") -> ParkedAct | None:
    """Park the write of *run* as a My Day decision of its asker.

    *db* is the caller's tenant session of the org of *run*. *run* is the
    ``run_tools.ChannelRun`` of a tag, so ``run.asker`` is set. Nothing here
    commits.

    Returns None, and writes nothing, while ``TEAM_CHANNELS_ORGS`` or
    ``DECISIONS_ORGS`` does not hold the org.

    Refusals BEFORE the savepoint raise :class:`ActRefused` before any
    write: no asker, a context tenant or a session org that is not the org
    of the run, a bad title or description, a scope that does not name
    ``create_task``, and an asker with no ``feature:projects``.

    Refusals INSIDE the savepoint come after the first write:
    ``decisions.DecisionRefused`` from ``ask_decision`` (for example the
    decider cannot open the task, or the context flag is off), or a database
    error. The savepoint rolls back the personal project, the subject task
    and the decision, so no row stays. The error then goes to the caller.
    """
    # Inside the function: `routes/projects` imports the admin routes, and
    # those import this package. `current_tenant` reads a ContextVar only.
    from acb_common.db import current_tenant

    from gateway.routes.projects.decisions import decisions_allowed

    org = str(getattr(run, "organization_id", "") or "").strip().lower()
    if not team_channels_allowed(org) or not decisions_allowed(org):
        return None
    asker = str(getattr(run, "asker", "") or "").strip().lower()
    if not asker or "@" not in asker:
        raise ActRefused(NO_ASKER, "Only a member who tagged the bot can ask for a task.")
    # The tenant of the context must be the org of the run, before any read
    # or write. `ask_decision` reads it, and an unbound value refuses too.
    if str(current_tenant() or "").strip().lower() != org:
        raise ActRefused(WRONG_ORG, "The context is not bound to the org of the run.")
    cid = _channel_uuid(getattr(run, "channel_id", None))
    bound = (await db.execute(text(_BOUND_ORG_SQL))).scalar()
    if cid is None or not bound or str(bound).lower() != org:
        raise ActRefused(WRONG_ORG, "The session is not bound to the org of the run.")
    planned_title, planned_description = clean_task(title, description)

    from gateway.team_channels.read_scope import _has_permission, channel_read_scope

    scope = await channel_read_scope(db, cid, asker)
    if scope.reason is not None or CREATE_TASK not in scope.actions:
        raise ActRefused(NOT_ALLOWED, "The policy of this channel does not allow a task.")
    if not await _has_permission(db, asker, "feature:projects"):
        raise ActRefused(NO_PROJECTS, "The asker cannot use Projects.")

    from gateway.routes.projects.core import load_default_status
    from gateway.routes.projects.decisions import ask_decision
    from gateway.routes.projects.personal import create_personal_task, ensure_personal_project

    async with db.begin_nested():
        project = await ensure_personal_project(db, asker)
        project_id = str(project.id)
        digest = act_digest(channel_id=cid, asker=asker, project_id=project_id,
                            title=planned_title, description=planned_description)
        status = await load_default_status(db, project_id)
        task = await create_personal_task(
            db, asker, project_id, project_id, str(status.id),
            {"title": QUESTION,
             "description": act_detail(planned_title, planned_description),
             "source": "automation"},
            announce=False,
        )
        task_id = str(task.id)
        act_id = str(uuid.uuid4())
        decision = await ask_decision(
            db,
            task_id=task_id,
            decider=asker,
            question=QUESTION,
            options=[dict(o) for o in OPTIONS],
            asked_by=asked_by(cid),
            source="channel",
            payload={ACT_ID: act_id, CHANNEL_ID: cid, WRITE_DIGEST: digest},
            expires_in=ACT_LIFE,
        )
        await db.execute(text(_INSERT_SQL), {
            "id": act_id, "cid": cid, "asker": asker, "did": decision["id"],
            "digest": digest, "pid": project_id, "title": planned_title,
            "description": planned_description,
        })
    return ParkedAct(act_id=act_id, decision_id=str(decision["id"]), subject_task_id=task_id,
                     project_id=project_id, write_digest=digest)


async def read_act(db: Any, act_id: Any) -> dict[str, Any] | None:
    """One act of the bound org, or None. A bad id reads nothing."""
    aid = _channel_uuid(act_id)
    if aid is None:
        return None
    row = (await db.execute(text(_READ_SQL), {"id": aid})).mappings().first()
    return dict(row) if row is not None else None
