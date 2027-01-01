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

FO-43c-2b (task 6100) adds the moves of the settle here, so this module
stays the ONE writer of ``team_channel_acts``. :func:`parked_acts` lists the
parked acts of the bound org. :func:`claim_parked_act` is the compare-and-set
``parked`` to ``running``. :func:`end_act` and :func:`finish_act` end an act.
``settle.py`` decides which move runs, and it calls only these.

Rules that must stay true:

* It is the ONE writer of ``team_channel_acts``, and the one caller in the
  package of ``create_personal_task(announce=False)``
  (``test_team_channel_structure.py``).
* It runs in the caller's tenant session, and it opens no connection. It
  takes the org and the asker from the run, never from a model. The tenant
  of the context (``current_tenant``, a ContextVar) and the bound org of the
  session must both be the org of the run (R5). Each check runs before the
  first write.
* With ``DECISIONS_ORGS`` off for the org, or with the channel shut
  (``flags.channel_open``), it writes nothing. A linked WhatsApp group asks
  ``TEAM_CHATS_REPLY_ORGS``, and each other channel ``TEAM_CHANNELS_ORGS``.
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
import re
import unicodedata
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import text

from gateway.team_channels.flags import acts_allowed, channel_open
from gateway.team_channels.policy import CREATE_TASK
from gateway.team_channels.store import (
    _BOUND_ORG,
    IMPORT_PREFIX,
    REMOVED_PREFIX,
    WAL_PREFIX,
    _channel_uuid,
    resolve_channel,
)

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

#: The most characters of the name of the asker in :func:`waiting_line`.
NAME_MAX = 60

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

#: The columns of a move of the settle: the act columns and the org.
_SETTLE_COLUMNS = f"organization_id::text AS organization_id, {_ACT_COLUMNS}"

#: The parked acts of the bound org that are ready to settle, the oldest
#: first. An act is ready when its decision has an answer or is past its
#: expiry by the DB clock, or when its decision is missing. So a waiting card
#: never takes a place in the batch, and many open cards cannot hold back a
#: newer answer. Each org clause holds on its own where a role skips RLS.
#: ``:groups`` and ``:others`` are the two flags. A group of Team chats asks the
#: first one, also after its link ended: the asker said Yes, and nothing more
#: goes to the group. A removed channel no longer says which kind it was, so either
#: flag settles its act. An act of a shut channel stays out of the batch.
_PARKED_SQL = f"""
SELECT a.organization_id::text AS organization_id, a.id::text AS id,
       a.channel_id::text AS channel_id, a.asker,
       a.decision_id::text AS decision_id, a.write_digest,
       a.project_id::text AS project_id, a.title, a.description, a.state,
       a.task_id::text AS task_id, a.created_at, a.updated_at, a.settled_at
  FROM team_channel_acts a
  LEFT JOIN pm_decisions d
         ON d.organization_id = {_BOUND_ORG}
        AND d.id = a.decision_id
  LEFT JOIN team_channels c
         ON c.organization_id = {_BOUND_ORG}
        AND c.id = a.channel_id
 WHERE a.organization_id = {_BOUND_ORG}
   AND CASE WHEN starts_with(c.provider_id, '{REMOVED_PREFIX}')
            THEN CAST(:groups AS boolean) OR CAST(:others AS boolean)
            WHEN c.kind = 'whatsapp_group'
                 AND (starts_with(c.provider_id, '{WAL_PREFIX}')
                      OR starts_with(c.provider_id, '{IMPORT_PREFIX}'))
            THEN CAST(:groups AS boolean) ELSE CAST(:others AS boolean) END
   AND a.state = '{PARKED}'
   AND (d.id IS NULL OR d.answered_at IS NOT NULL OR d.expires_at <= now())
 ORDER BY a.created_at, a.id
 LIMIT :limit
"""

#: The compare-and-set of the settle. Only one caller moves an act out of
#: ``parked``, so one decision makes one task at most.
_CLAIM_SQL = f"""
UPDATE team_channel_acts
   SET state = '{RUNNING}', updated_at = now()
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:id AS uuid)
   AND state = '{PARKED}'
RETURNING {_SETTLE_COLUMNS}
"""

#: The end of an act with no task: ``refused`` or ``expired``.
_END_SQL = f"""
UPDATE team_channel_acts
   SET state = :to_state, updated_at = now(), settled_at = now()
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:id AS uuid)
   AND state = :from_state
RETURNING id::text AS id
"""

#: The end of an act with its task.
_FINISH_SQL = f"""
UPDATE team_channel_acts
   SET state = '{DONE}', task_id = CAST(:tid AS uuid), updated_at = now(),
       settled_at = now()
 WHERE organization_id = {_BOUND_ORG}
   AND id = CAST(:id AS uuid)
   AND state = '{RUNNING}'
RETURNING id::text AS id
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

    Returns None, and writes nothing, while ``DECISIONS_ORGS`` does not hold the
    org, or while no run may open in the channel (``run_tools.is_open``).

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
    # those import this package. `current_tenant` reads a ContextVar only,
    # and `session_actor` names the asker on the caller's session (LOG-2).
    from acb_common.db import current_tenant, session_actor

    from gateway.routes.projects.decisions import decisions_allowed

    org = str(getattr(run, "organization_id", "") or "").strip().lower()
    if not acts_allowed(org) or not decisions_allowed(org):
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

    from gateway.team_channels.run_tools import is_open

    channel = await resolve_channel(db, cid)
    if channel is None or not await is_open(db, channel):
        return None

    from gateway.team_channels.read_scope import _has_permission, channel_read_scope

    scope = await channel_read_scope(db, cid, asker)
    if scope.reason is not None or CREATE_TASK not in scope.actions:
        raise ActRefused(NOT_ALLOWED, "The policy of this channel does not allow a task.")
    if not await _has_permission(db, asker, "feature:projects"):
        raise ActRefused(NO_PROJECTS, "The asker cannot use Projects.")

    from gateway.routes.projects.core import load_default_status
    from gateway.routes.projects.decisions import ask_decision
    from gateway.routes.projects.personal import create_personal_task, ensure_personal_project

    async with session_actor(db, asker, channel="chat"), db.begin_nested():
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


#: What a name can hold beside its letters, marks and digits.
_NAME_SIGNS = " .'-\u2019"
#: The end of a web address: a dot, then two letters or more with no space. Or the
#: dot of an address in numbers. The text has no marks then, in any script.
_WEB_ADDRESS = re.compile(r"\.[^\W\d_]{2,}|\d\.\d")
#: Seven digits or more, with or without signs between them: a phone number.
_PHONE = re.compile(r"\d(?:[\W_]*\d){6,}")
#: What stands before the first letter. A dash or "1." there starts a list in WhatsApp.
_BEFORE_LETTERS = re.compile(r"^[\W\d_]+")


def _shown_name(name: str) -> str:
    """*name* as Mira can write it in a group. A new member has the address as
    the name, and that never goes out. Neither does a phone number, a web address or a
    sign that WhatsApp formats, because Mira would say it as her own words."""
    if "@" in name or "/" in name:
        return ""
    kept = "".join(c for c in " ".join(name.split())
                   if c.isalnum() or c in _NAME_SIGNS or unicodedata.category(c) in ("Mn", "Mc"))
    # After the filter: a sign that it took, or an unseen mark, could split an address.
    bare = "".join(c for c in kept if unicodedata.category(c) not in ("Mn", "Mc"))
    bare = unicodedata.normalize("NFKC", bare)  # a circled or a raised digit is a digit too
    if _WEB_ADDRESS.search(bare) or _PHONE.search(bare):
        return ""
    return " ".join(_BEFORE_LETTERS.sub("", kept).split())[:NAME_MAX].rstrip()


def waiting_line(name: str, act: ParkedAct, org: str) -> str:
    """The line that says in the group that *act* waits, with the link of its
    card. The subject task is private, so the link shows another member nothing."""
    from acb_common.brand import branded

    from gateway.reach.push_message import task_url
    from gateway.routes.email.transport.oauth import _workbench_public_url

    who = _shown_name(name)
    ask = f"confirm in {branded('Metorite')}: "
    link = _workbench_public_url().rstrip("/") + task_url(act.subject_task_id, org)
    return (f"{who}, {ask}" if who else ask[0].upper() + ask[1:]) + link


async def read_act(db: Any, act_id: Any) -> dict[str, Any] | None:
    """One act of the bound org, or None. A bad id reads nothing."""
    aid = _channel_uuid(act_id)
    if aid is None:
        return None
    row = (await db.execute(text(_READ_SQL), {"id": aid})).mappings().first()
    return dict(row) if row is not None else None


# ── The moves of the settle (FO-43c-2b) ─────────────────────────────────────
#
# ``settle.py`` is the one caller of these four. Each runs in the caller's
# tenant session, and each names the bound org in its SQL.

#: The most acts that one settle pass of one org reads.
SETTLE_BATCH = 100


async def parked_acts(db: Any, limit: int | None = None) -> list[dict[str, Any]]:
    """The parked acts of the bound org that are ready to settle, the oldest
    first. *limit* defaults to :data:`SETTLE_BATCH`, read on each call."""
    from acb_common.db import current_tenant

    org = current_tenant()
    cap = SETTLE_BATCH if limit is None else limit
    rows = (await db.execute(text(_PARKED_SQL), {
        "limit": int(cap), "groups": channel_open(org, True),
        "others": channel_open(org, False)})).mappings().all()
    return [dict(r) for r in rows]


async def claim_parked_act(db: Any, act_id: Any) -> dict[str, Any] | None:
    """Move one act from ``parked`` to ``running``, or None.

    None means that the act is not parked in the bound org. Another settle
    moved it first, or it ended. The caller then writes nothing.
    """
    aid = _channel_uuid(act_id)
    if aid is None:
        return None
    row = (await db.execute(text(_CLAIM_SQL), {"id": aid})).mappings().first()
    return dict(row) if row is not None else None


async def end_act(db: Any, act_id: Any, *, from_state: str, to_state: str) -> bool:
    """End one act with no task. True when this call moved it."""
    if from_state not in (PARKED, RUNNING) or to_state not in (REFUSED, EXPIRED):
        raise ValueError(f"end_act moves parked or running to refused or expired, "
                         f"not {from_state} to {to_state}")
    aid = _channel_uuid(act_id)
    if aid is None:
        return False
    row = (await db.execute(text(_END_SQL), {
        "id": aid, "from_state": from_state, "to_state": to_state})).first()
    return row is not None


async def finish_act(db: Any, act_id: Any, task_id: Any) -> bool:
    """Write the task of one running act, and set it ``done``. True when
    this call moved it."""
    aid, tid = _channel_uuid(act_id), _channel_uuid(task_id)
    if aid is None or tid is None:
        return False
    row = (await db.execute(text(_FINISH_SQL), {"id": aid, "tid": tid})).first()
    return row is not None
